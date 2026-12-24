// Keep the launcher small. Forking directly from Python inflates child peak RSS.
// Linux wait4 reports ru_maxrss in KiB. Forward stdout and append metrics to stderr.
#define _GNU_SOURCE
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

int main(int argc, char **argv) {
    struct timespec begin, end;
    struct rusage usage;
    int status;
    if (argc < 2 || clock_gettime(CLOCK_MONOTONIC, &begin)) return 1;
    pid_t child = fork();
    if (child == 0) {
        execvp(argv[1], argv + 1);
        perror("execvp");
        _exit(127);
    }
    if (child < 0 || wait4(child, &status, 0, &usage) != child ||
        clock_gettime(CLOCK_MONOTONIC, &end)) return 1;
    if (!WIFEXITED(status) || WEXITSTATUS(status)) return 1;
    long long ns = (end.tv_sec - begin.tv_sec) * 1000000000LL + end.tv_nsec - begin.tv_nsec;
    fprintf(stderr, "%lld %ld\n", ns, usage.ru_maxrss);
    return 0;
}
