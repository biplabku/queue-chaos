#!/usr/bin/env python3
"""Backport agenda PR #1825 (92459a7: renew lock at start with compare-and-set) into compiled agenda 6.2.x
work dirs, for D12b flag 2 reruns. Makes work/agenda-<v>-pr1825 (APFS clone of work/agenda-<v>) and patches dist JS.
Usage: patch_pr1825.py 6.2.5 6.2.6 ..."""
import os, subprocess, sys
W = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'work')
JOB = '''    async renewLockBeforeRun() {
        // backport of agenda PR #1825 (92459a7)
        const expectedLockedAt = this.attrs.lockedAt;
        if (!expectedLockedAt) {
            return true;
        }
        const newLockedAt = new Date();
        const { db } = this.agenda;
        if (db.renewLock) {
            const renewed = await db.renewLock(this.attrs, expectedLockedAt, newLockedAt, {
                lastModifiedBy: this.agenda.attrs.name || undefined
            });
            if (!renewed) {
                return false;
            }
        }
        this.attrs.lockedAt = newLockedAt;
        return true;
    }
'''
PROC = '''                if (!(await job.renewLockBeforeRun())) {
                    // backport of agenda PR #1825 (92459a7)
                    log.extend('runOrRetry')('[%s:%s] lock was taken over by another worker before start, skipping', job.attrs.name, job.attrs._id);
                    this.agenda.logJobEvent?.({ level: 'warn', event: 'expired', jobId: job.attrs._id?.toString(), jobName: job.attrs.name, message: 'lock was taken over by another worker before the job started; skipped' });
                    setImmediate(() => this.jobProcessing());
                    return;
                }
'''
REPO = '''    async renewLock(job, expectedLockedAt, newLockedAt, options) {
        // backport of agenda PR #1825 (92459a7)
        if (!job._id) {
            return false;
        }
        const result = await this.collection.updateOne({ _id: new ObjectId(job._id.toString()), lockedAt: new Date(expectedLockedAt) }, { $set: { lockedAt: newLockedAt, lastModifiedBy: options?.lastModifiedBy ?? null } });
        return result.matchedCount === 1;
    }
'''
def patch(path, anchor, text, after):
    s = open(path).read()
    assert s.count(anchor) == 1, (path, anchor, s.count(anchor))
    assert 'PR #1825' not in s, ('already patched', path)
    i = s.index(anchor)
    if after:
        i = s.index('\n', i) + 1
    open(path, 'w').write(s[:i] + text + s[i:])
for v in sys.argv[1:]:
    src, dst = f'{W}/agenda-{v}', f'{W}/agenda-{v}-pr1825'
    if not os.path.exists(dst):
        subprocess.run(['cp', '-Rc', src, dst], check=True)
    nm = f'{dst}/node_modules'
    patch(f'{nm}/agenda/dist/Job.js', '    async run() {', JOB, after=False)
    patch(f'{nm}/agenda/dist/JobProcessor.js', "('[%s:%s] processing job', job.attrs.name", PROC, after=True)
    patch(f'{nm}/@agendajs/mongo-backend/dist/MongoJobRepository.js', '    async unlockJob(job) {', REPO, after=False)
    for f in ('agenda/dist/Job.js', 'agenda/dist/JobProcessor.js', '@agendajs/mongo-backend/dist/MongoJobRepository.js'):
        subprocess.run(['node', '--check', f'{nm}/{f}'], check=True)
    print('patched', dst)
