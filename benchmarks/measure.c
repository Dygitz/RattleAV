// Keep the launcher small. Forking directly from Python inflates child peak RSS.
// Linux wait4 reports ru_maxrss in KiB. Forward stdout and append metrics to stderr.
#define _GNU_SOURCE
#include <stdio.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

int main(int argc, char **argv) {
    struct timespec begin, end;
    struct rusage usage;
    int status;
    int cpu = argc > 1 && !strcmp(argv[1], "--cpu");
    if (cpu) { ++argv; --argc; }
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
    fprintf(stderr, "%lld %ld", ns, usage.ru_maxrss);
    if (cpu) {
        long long us = (usage.ru_utime.tv_sec + usage.ru_stime.tv_sec) * 1000000LL
                     + usage.ru_utime.tv_usec + usage.ru_stime.tv_usec;
        fprintf(stderr, " %lld", us);
    }
    fputc('\n', stderr);
    return 0;
}
