/* Counts the submission's live heap blocks across threads; renamed in by -D. */
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>

static pthread_mutex_t	g_lock = PTHREAD_MUTEX_INITIALIZER;
static long				g_live;
static long				g_total;

void	*h_cx_malloc(size_t size)
{
	void	*block;

	block = malloc(size);
	if (block)
	{
		pthread_mutex_lock(&g_lock);
		g_live++;
		g_total++;
		pthread_mutex_unlock(&g_lock);
	}
	return (block);
}

void	h_cx_free(void *block)
{
	if (!block)
		return ;
	pthread_mutex_lock(&g_lock);
	g_live--;
	pthread_mutex_unlock(&g_lock);
	free(block);
}

int	h_student_main(int argc, char **argv);

int	main(int argc, char **argv)
{
	int			code;
	const char	*path;
	FILE		*report;

	code = h_student_main(argc, argv);
	path = getenv("CLAUDENETTE_CX_REPORT");
	if (path && (report = fopen(path, "w")))
	{
		fprintf(report, "%ld %ld\n", g_live, g_total);
		fclose(report);
	}
	return (code);
}
