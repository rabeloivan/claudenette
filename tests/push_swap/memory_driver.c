/* Harness only: student allocations are renamed, libc allocations are excluded. */
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include "free_tracker.h"

int h_student_main(int argc, char **argv);
void h_ps_raw_free(void *ptr);
static int finished;

static void finish(void)
{
    char buffer[160];
    const char *path;
    int fd;
    int size;

    if (finished)
        return;
    finished = 1;
    h_check_redzones();
    path = getenv("CLAUDENETTE_PS_REPORT");
    if (!path)
        _exit(91);
    fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (fd < 0)
        _exit(92);
    size = snprintf(buffer, sizeof(buffer), "%ld %d\n",
                    h_alloc_attempts(), h_alloc_live());
    if (write(fd, buffer, (size_t)size) != size)
        _exit(93);
    close(fd);
}

void h_ps_free(void *ptr)
{
    if (ptr && !h_alloc_base(ptr))
    {
        write(1, "INVALID OR DOUBLE FREE\n", 23);
        _exit(94);
    }
    h_ps_raw_free(ptr);
}

void h_ps_exit(int status)
{
    finish();
    _exit(status);
}

int main(int argc, char **argv)
{
    const char *failure;
    long position;
    int status;

    failure = getenv("CLAUDENETTE_PS_FAIL");
    position = failure ? strtol(failure, NULL, 10) : -1;
    h_alloc_begin(position);
    status = h_student_main(argc, argv);
    finish();
    return status;
}
