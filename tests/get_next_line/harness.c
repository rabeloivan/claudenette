/* Claudenette's driver. read is renamed only in the student's translation
* units. */
#ifdef read
# undef read
#endif
#include <unistd.h>
#include <stdlib.h>
#include <fcntl.h>
#include <string.h>
#include <errno.h>
#include <stdio.h>
#include <limits.h>
#ifdef GNL_TRACK_MEMORY
# include "../free_tracker.h"
#endif

char	*get_next_line(int fd);

#define INPUT_LIMIT 65536

static unsigned char	g_expected[3][INPUT_LIMIT];
static size_t			g_lengths[3];
static size_t			g_offsets[3];
static size_t			g_line_numbers[3];
static int				g_descriptors[3];
static int				g_short_limit;
static int				g_error_after = -1;
static int				g_positive_reads;
static int				g_fail_every_read;
#ifdef GNL_TRACK_MEMORY

static long				g_failure_at = -1;
#endif

static int				g_failure_observed;

static void	fail(const char *message)
{
	write(2, message, strlen(message));
	write(2, "\n", 1);
	exit(1);
}

ssize_t	gnl_read(int fd, void *buffer, size_t count)
{
#ifdef BUFFER_SIZE
	/* The subject: BUFFER_SIZE "will define the buffer size for read()".
	Zero-count probes stay allowed; any other count must be BUFFER_SIZE. */
	if (count && count != (size_t)BUFFER_SIZE)
	{
		char	message[128];

		snprintf(message, sizeof(message),
			"read was called with count %lu; every read must request "
			"BUFFER_SIZE (%ld) bytes",
			(unsigned long)count, (long)BUFFER_SIZE);
		fail(message);
	}
#endif
	/* Includes zero-count probes such as read(fd, NULL, 0). */
	if (g_fail_every_read)
	{
		errno = EIO;
		return (-1);
	}
	if (count && g_error_after >= 0 && g_positive_reads >= g_error_after)
	{
		errno = EIO;
		return (-1);
	}
	if (g_short_limit && count > (size_t)g_short_limit)
		count = (size_t)g_short_limit;
	if (count)
		g_positive_reads++;
	return (read(fd, buffer, count));
}

static void	load(int slot, const char *path)
{
	int		fd;
	ssize_t	count;

	fd = open(path, O_RDONLY);
	if (fd < 0)
		fail("harness could not open its generated input");
	while ((count = read(fd, g_expected[slot] + g_lengths[slot],
				INPUT_LIMIT - g_lengths[slot]))
		> 0)
		g_lengths[slot] += (size_t)count;
	close(fd);
	if (count < 0 || g_lengths[slot] == INPUT_LIMIT)
		fail("harness input is unreadable or exceeds its capacity");
	g_descriptors[slot] = open(path, O_RDONLY);
	if (g_descriptors[slot] < 0)
		fail("harness could not open the student's input descriptor");
}

static void	check_memory(void)
{
#ifdef GNL_TRACK_MEMORY
	h_check_redzones();
	if (h_alloc_live())
		fail("allocated memory remains after EOF or an error");
#endif
}

static void	wrong_byte(
	int slot, size_t position, unsigned char wanted, unsigned char actual)
{
	char	message[160];

	snprintf(message, sizeof(message),
		"line %lu, byte %lu: expected 0x%02x, got 0x%02x",
		(unsigned long)g_line_numbers[slot] + 1, (unsigned long)position + 1,
		(unsigned int)wanted, (unsigned int)actual);
	fail(message);
}

static int	next_line(int slot)
{
	char	*line;
	size_t	length;
	size_t	index;

	line = get_next_line(g_descriptors[slot]);
#ifdef GNL_TRACK_MEMORY
	h_check_redzones();
	if (g_failure_at >= 0 && h_alloc_attempts() > g_failure_at)
	{
		if (line)
			fail("allocation failure must return NULL");
		g_failure_observed = 1;
		return (0);
	}
	if (line && !h_alloc_owned(line))
		fail(
			"the returned line is not a live, independently freeable "
			"allocation");
#endif
	if (g_offsets[slot] == g_lengths[slot])
	{
		if (line)
			fail("EOF must return NULL, including on repeated calls");
		return (0);
	}
	if (!line)
		fail("returned NULL before the next complete line");
	length = 0;
	while (g_offsets[slot] + length < g_lengths[slot])
	{
		length++;
		if (g_expected[slot][g_offsets[slot] + length - 1] == '\n')
			break ;
	}
	index = 0;
	while (index < length)
	{
		if ((unsigned char)line[index] != g_expected[slot][g_offsets[slot]
			+ index])
			wrong_byte(slot, index, g_expected[slot][g_offsets[slot] + index],
				(unsigned char)line[index]);
		index++;
	}
	if (line[length] != '\0')
		fail("line must end with a zero byte immediately after its contents");
	g_offsets[slot] += length;
	g_line_numbers[slot]++;
	free(line);
	return (1);
}

static void	session(int files)
{
	int	active;
	int	slot;

	active = 1;
	while (active && !g_failure_observed)
	{
		active = 0;
		slot = 0;
		while (slot < files && !g_failure_observed)
			active |= next_line(slot++);
	}
	if (!g_failure_observed)
	{
		slot = 0;
		while (slot < files)
			next_line(slot++);
	}
	check_memory();
}

static void	pipe_input(int use_stdin)
{
	int		ends[2];
	ssize_t	written;

	if (pipe(ends) < 0)
		fail("harness could not create a pipe");
	written = write(ends[1], g_expected[0], g_lengths[0]);
	if (written < 0 || (size_t)written != g_lengths[0])
		fail("harness could not fill its small pipe input");
	close(g_descriptors[0]);
	g_descriptors[0] = ends[0];
	if (use_stdin)
	{
		if (dup2(ends[0], STDIN_FILENO) < 0)
			fail("harness could not connect stdin");
		close(ends[0]);
		g_descriptors[0] = STDIN_FILENO;
	}
	/* Every complete line already sent must return while the writer stays open,
	including a second newline held in the student's pending buffer. */
	while (memchr(g_expected[0] + g_offsets[0], '\n',
			g_lengths[0] - g_offsets[0]))
		next_line(0);
	close(ends[1]);
	session(1);
}

int	main(int argc, char **argv)
{
	int		files;
	int		slot;
	char	*line;

#ifdef GNL_TRACK_MEMORY
	char	number[48];
	int		size;
#endif
	if (argc < 3)
		fail("harness needs a scenario and an input path");
	files = (!strcmp(argv[1], "multi") || !strcmp(argv[1], "multi_error")
			|| !strcmp(argv[1], "partial_multi")) ?
		3 :
		1;
	if (argc < files + 2)
		fail("harness needs one input per descriptor");
	for (slot = 0; slot < files; slot++)
		load(slot, argv[slot + 2]);
	if (!strcmp(argv[1], "short") || !strcmp(argv[1], "multi_error"))
		g_short_limit = 3;
	if (!strcmp(argv[1], "read_error") || !strcmp(argv[1], "pending_error")
		|| !strcmp(argv[1], "next_call_error"))
	{
		g_short_limit = 3;
		g_error_after = 2;
	}
#ifdef GNL_TRACK_MEMORY
	if (!strcmp(argv[1], "allocation_failure"))
	{
		if (argc < 4)
			fail("harness needs the failed allocation index");
		g_failure_at = strtol(argv[3], NULL, 10);
	}
	h_alloc_begin(g_failure_at);
#endif
	if (!strcmp(argv[1], "pending_error"))
	{
		g_error_after = -1;
		next_line(0);
		g_error_after = g_positive_reads + 2;
	}
	if (!strcmp(argv[1], "next_call_error"))
	{
		/* One line returned, a partial line pending: then every read fails,
		including a zero-count probe. NULL must clear the pending input, so
		the same descriptor number, reopened, starts again from byte one. */
		g_error_after = -1;
		next_line(0);
		g_fail_every_read = 1;
		line = get_next_line(g_descriptors[0]);
		if (line)
			fail("a read error at the start of a call must return NULL");
		check_memory();
		g_fail_every_read = 0;
		slot = open(argv[2], O_RDONLY);
		if (slot < 0 || dup2(slot, g_descriptors[0]) < 0)
			fail("harness could not reopen its input on the same descriptor");
		close(slot);
		g_offsets[0] = 0;
		g_line_numbers[0] = 0;
		g_short_limit = 0;
		session(1);
	}
	else if (!strcmp(argv[1], "multi_error"))
	{
		next_line(1);
		next_line(2);
		g_error_after = g_positive_reads + 2;
		line = get_next_line(g_descriptors[0]);
		if (line)
			fail("a read error on one descriptor must return NULL");
		g_error_after = -1;
		close(g_descriptors[0]);
		g_descriptors[0] = -1;
		g_offsets[0] = g_lengths[0];
		session(files);
	}
	else if (!strcmp(argv[1], "pipe") || !strcmp(argv[1], "stdin"))
		pipe_input(!strcmp(argv[1], "stdin"));
	else if (!strcmp(argv[1], "read_error") || !strcmp(argv[1], "pending_error")
		|| !strcmp(argv[1], "negative") || !strcmp(argv[1], "huge_fd")
		|| !strcmp(argv[1], "closed") || !strcmp(argv[1], "write_only")
		|| !strcmp(argv[1], "directory"))
	{
		if (!strcmp(argv[1], "negative"))
			g_descriptors[0] = -1;
		else if (!strcmp(argv[1], "huge_fd"))
			g_descriptors[0] = INT_MAX;
		else if (!strcmp(argv[1], "closed"))
			close(g_descriptors[0]);
		else if (!strcmp(argv[1], "write_only")
			|| !strcmp(argv[1], "directory"))
		{
			close(g_descriptors[0]);
			g_descriptors[0] = open(!strcmp(argv[1],
						"directory") ? "." : argv[2],
					!strcmp(argv[1], "directory") ? O_RDONLY : O_WRONLY);
			if (g_descriptors[0] < 0)
				fail("harness could not prepare an invalid read descriptor");
		}
		line = get_next_line(g_descriptors[0]);
		if (line)
			fail("read errors and invalid descriptors must return NULL");
		check_memory();
	}
#ifdef GNL_TRACK_MEMORY
	else if (!strcmp(argv[1], "partial") || !strcmp(argv[1], "partial_multi"))
	{
		/* The caller stops after one line per descriptor and closes them: count
		what is still allocated (valgrind's "still reachable"). Not a
		failure: the runner reports it as inconclusive. */
		for (slot = 0; slot < files; slot++)
			next_line(slot);
		for (slot = 0; slot < files; slot++)
			close(g_descriptors[slot]);
		h_check_redzones();
		size = snprintf(number, sizeof(number), "%d\n", h_alloc_live());
		write(1, number, (size_t)size);
		return (0);
	}
#endif
	else
		session(files);
#ifdef GNL_TRACK_MEMORY
	if (g_failure_at >= 0 && !g_failure_observed)
		fail("the requested allocation failure was never exercised");
	h_alloc_stop();
	if (!strcmp(argv[1], "measure"))
	{
		size = snprintf(number, sizeof(number), "%ld\n", h_alloc_attempts());
		write(1, number, (size_t)size);
	}
#endif
	for (slot = 0; slot < files; slot++)
		close(g_descriptors[slot]);
	return (0);
}
