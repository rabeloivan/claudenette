/* The machine's own lateness, measured alongside a simulation.
** A common correct solution, minus the dongles: one thread per coder sleeps
** the simulation's durations in usleep(250) steps, reading a stop flag under
** the shared mutex at every step, then logs "<start> <lateness>" under that
** mutex. The lateness is in whole milliseconds, as the log's timestamps are.
** Runs the given rounds, or until killed when rounds is 0.
** Usage: probe threads compile debug refactor rounds */
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>
#include <unistd.h>

static pthread_mutex_t	g_lock = PTHREAD_MUTEX_INITIALIZER;
static long				g_durations[3];
static long				g_rounds;
static int				g_stop;

static long	now_us(void)
{
	struct timeval	tv;

	gettimeofday(&tv, NULL);
	return (tv.tv_sec * 1000000L + tv.tv_usec);
}

static int	stopped(void)
{
	int	stop;

	pthread_mutex_lock(&g_lock);
	stop = g_stop;
	pthread_mutex_unlock(&g_lock);
	return (stop);
}

static void	sleep_until(long due)
{
	while (now_us() / 1000 < due && !stopped())
		usleep(250);
}

static void	*coder(void *arg)
{
	long	round;
	int		step;
	long	start;
	long	late;

	(void)arg;
	round = 0;
	while (g_rounds == 0 || round++ < g_rounds)
	{
		step = -1;
		while (++step < 3)
		{
			start = now_us() / 1000;
			sleep_until(start + g_durations[step]);
			pthread_mutex_lock(&g_lock);
			late = now_us() / 1000 - start - g_durations[step];
			printf("%ld %ld\n", start, late);
			fflush(stdout);
			pthread_mutex_unlock(&g_lock);
		}
	}
	return (NULL);
}

int	main(int argc, char **argv)
{
	pthread_t	*threads;
	long		count;
	long		i;

	if (argc != 6)
		return (2);
	count = atol(argv[1]);
	g_durations[0] = atol(argv[2]);
	g_durations[1] = atol(argv[3]);
	g_durations[2] = atol(argv[4]);
	g_rounds = atol(argv[5]);
	threads = malloc(sizeof(*threads) * count);
	if (!threads || count < 1)
		return (2);
	i = -1;
	while (++i < count)
		pthread_create(&threads[i], NULL, coder, NULL);
	i = -1;
	while (++i < count)
		pthread_join(threads[i], NULL);
	free(threads);
	return (0);
}
