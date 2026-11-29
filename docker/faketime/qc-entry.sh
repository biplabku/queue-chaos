#!/bin/sh
# libfaketime creates a 0600 POSIX semaphore + shm in /dev/shm on first use (this shell). The broker later drops to a
# non-root user and would die with "sem_open failed: Permission denied", so open the permissions first.
chmod 666 /dev/shm/*faketime* 2>/dev/null
exec docker-entrypoint.sh "$@"
