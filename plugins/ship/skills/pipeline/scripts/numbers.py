#!/usr/bin/env python3
"""numbers.py <transcript.jsonl> <number>[@word]...: where each number came from.

After a compaction, every number a PR body or card states is rechecked against recorded
output. A number counts only where something the session didn't write showed it: a tool
result, a background task's report, another session's message or Pete's. A match is the
session's own number read back, such as its PR viewed again, when the words just before it
or just after it, up to three, are words the session had already written beside that
number in a message or a tool call. A bare match, with no words beside it, is its own when
the call that printed it had the number in it. Order alone can't tell: muse-spaces' first
20000 was `s.length>20000` in a script, hours before its fuzz printed 20000 runs. A line of
this script's own report never counts, wherever it turns up. A match stops at digits, so 97%
is not 197%. A number the session worked out in its head, such as a sum, may be in no
output, so check its parts. A bare number matches noise, such as a clock time or a grep line
number: 43@test counts a 43 only with a word starting "test" among the three words of
letters on either side, on its own line, as plain-bot-names' vitest line had and its ps
listing didn't. The Read tool's line numbers never count. Prints the newest three sources
per number, each with its time, and n/m also finds "n of m". A figure whose newest source is
older than a commit on this checkout that changed more than docs, cards and shots is named with
those commits: cel-605's "3 of 600 runs" came from a cut its next four commits changed, and the
final tree's reruns gave 0 of 1,200. Rerun such a figure, or say which cut it measured. Exit 1
when a number has no source, 2 on a bad argument. The recap prints the transcript's path.
numbers.py --selftest
"""
import calendar, json, os, re, subprocess, sys, time

REPORT = re.compile(r'\s*(?:\d+(?:\t|→))?== \S+: ')  # a report line, bare or read back with line numbers


def events(path):
    """(kind, text, call, ts): 'src' for output the session didn't write, with the input of the
    tool call that printed it when there is one; 'own' for what the session wrote; ts is the
    row's time, '' when it has none. Output of a call that read this transcript is its own
    record read back, never a source: cel-605 grepped its 05:41 fuzz line at 06:46, after the
    commits that changed what it measured."""
    calls, record, readers = {}, os.path.basename(path), set()
    for line in open(path, encoding='utf-8', errors='replace'):
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict) or o.get('type') == 'api-request-blob':
            continue  # an API request's copy of rows above, with no time and no call
        ts = o.get('timestamp') if isinstance(o.get('timestamp'), str) else ''
        a = o.get('attachment')
        if isinstance(a, dict) and a.get('type') == 'queued_command' and isinstance(a.get('prompt'), str):
            yield 'src', a['prompt'], '', ts  # background results and other sessions' messages
            continue
        msg = o.get('message') if isinstance(o.get('message'), dict) else {}
        content = msg.get('content')
        origin = o.get('origin') if isinstance(o.get('origin'), dict) else {}
        if (o.get('type') == 'user' and not o.get('isCompactSummary')
                and origin.get('kind') in ('human', 'peer', 'task-notification')):
            yield 'src', content if isinstance(content, str) else ' '.join(
                x.get('text', '') for x in content or [] if isinstance(x, dict) and x.get('type') == 'text'), '', ts
            continue  # Pete's words, another session's message, a background result
        if not isinstance(content, list):
            continue
        mine = (msg.get('role') or o.get('type')) == 'assistant'
        for c in content:
            if not isinstance(c, dict):
                continue
            if c.get('type') == 'tool_result':
                body, call = c.get('content'), calls.pop(c.get('tool_use_id'), '')
                asked = re.sub(r'numbers\.py\s+\S*' + re.escape(record), '', call)  # this script, chained with a real run
                if record in asked or any(r in asked for r in readers):
                    continue
                yield 'src', body if isinstance(body, str) else ' '.join(
                    x.get('text', '') for x in body or [] if isinstance(x, dict)), call, ts
            elif mine and c.get('type') == 'text':
                yield 'own', c.get('text') or '', '', ts
            elif mine and c.get('type') == 'tool_use':
                text = json.dumps(c.get('input'), ensure_ascii=False)
                if c.get('id'):
                    calls[c['id']] = text
                fp = c.get('input', {}).get('file_path') if isinstance(c.get('input'), dict) else None
                if record in text and isinstance(fp, str):
                    readers.add(os.path.basename(fp))  # a script that reads the record, run later by its own name
                yield 'own', text, '', ts


def words(s):
    s = re.sub(r'\\[nrt]', ' ', s)              # a line break inside a tool call's JSON
    s = re.sub(r'(?m)^\s*\d+(?:\t|→)', ' ', s)  # the Read tool's line numbers
    return re.findall(r'\d+|[a-z]+', s.lower())


def find(path, nums):
    near = {n: n.partition('@')[2].lower() for n in nums}
    def pat(n):
        n = n.partition('@')[0]
        a, slash, b = n.partition('/')  # 20/120 is how a PR writes vitest's "20 of 120"
        num = lambda s: ',?'.join(re.escape(ch) for ch in s.replace(',', ''))  # 1200 is also 1,200
        body = (num(a) + r'(?:/|\s+(?i:out\s+of|of)\s+)' + num(b) if slash and re.fullmatch(r'[\d,.]+', a + b)
                else re.escape(n))
        return re.compile(r'(?<!\d)(?<!\d[.,])' + body + r'(?!\d)(?![.,]\d)')
    pats = {n: pat(n) for n in nums}
    hits = {n: [] for n in nums}
    times = {n: [] for n in nums}
    echoes = {n: 0 for n in nums}
    seen = {n: set() for n in nums}  # the words the session wrote beside each number
    for kind, text, call, ts in events(path):
        for n, p in pats.items():
            for m in p.finditer(text):
                head = re.split(r'\n|\\n', text[max(0, m.start() - 200):m.start()])[-1]
                tail = re.split(r'\n|\\n', text[m.end():m.end() + 200])[0]
                if not head.strip() and tail[:1] in ('\t', '→'):
                    continue  # the Read tool's line number, not a number the file holds
                before = words(text[max(0, m.start() - 200):m.start()])[-3:]
                after = words(text[m.end():m.end() + 200])[:3]
                if kind == 'own':
                    seen[n].update([('<',) + tuple(before[-k:]) for k in range(1, len(before) + 1)]
                                   + [('>',) + tuple(after[:k]) for k in range(1, len(after) + 1)])
                elif REPORT.match(text, text.rfind('\n', 0, m.start()) + 1):
                    continue
                elif near[n] and not any(w.startswith(near[n]) for w in re.findall(r'[a-z]+', head.lower())[-3:]
                                         + re.findall(r'[a-z]+', tail.lower())[:3]):
                    continue
                elif (('<',) + tuple(before) in seen[n] or ('>',) + tuple(after) in seen[n]
                        if before or after else p.search(call)):
                    echoes[n] += 1
                else:
                    hits[n].append(text[max(0, m.start() - 160):m.end() + 100].replace('\n', ' '))
                    times[n].append(ts)
    return {n: hits[n][-3:] for n in nums}, echoes, {n: times[n][-3:] for n in nums}


def changed_since(ts):
    """The commits on this checkout's first-parent line, a minute or more after ts, that change
    more than docs, cards and shots, newest first. A commit within the minute records the tree
    the run ran on: cel-427 printed 77 tests and committed them four seconds later."""
    m = re.match(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d', ts)
    if not m:
        return []
    since = calendar.timegm(time.strptime(m[0], '%Y-%m-%dT%H:%M:%S')) + 60
    try:
        out = subprocess.run(
            ['git', 'log', f'--since=@{since} +0000', '--first-parent', '--date=format-local:%m-%d %H:%M UTC',
             '--format=%h, %cd, %s', 'HEAD', '--', ':/',
             *(f':(top,exclude,icase)*.{e}' for e in ('md', 'html', 'png', 'jpg', 'jpeg', 'webp', 'gif'))],
            capture_output=True, text=True, timeout=20, env={**os.environ, 'TZ': 'UTC'})
    except (OSError, subprocess.SubprocessError):
        return []
    return out.stdout.splitlines() if out.returncode == 0 else []


def when(ts):
    return f"{ts[5:10]} {ts[11:16]} UTC" if re.match(r'\d{4}-\d\d-\d\dT\d\d:\d\d', ts) else 'no time'


def main(argv):
    if argv[1:] == ['--selftest']:
        return selftest()
    if len(argv) < 3:
        print(__doc__.strip().splitlines()[0], file=sys.stderr)
        return 2
    for a in argv[2:]:
        n, at, w = a.partition('@')
        if not n or at and not re.fullmatch(r'[A-Za-z]+', w):
            print(f'numbers.py: {a}: a number, and after @ one word of letters', file=sys.stderr)
            return 2
    hits, echoes, times = find(argv[1], argv[2:])
    missing = 0
    for n, ctxs in hits.items():
        if not ctxs:
            missing += 1
            print(f'== {n}: in no output the session didn\'t write'
                  + (', only its own words read back' if echoes[n] else ''))
        for ctx, ts in zip(ctxs, times[n]):
            print(f'== {n}: [{when(ts)}] ...{ctx}...')
        newest = max(times[n], default='')
        later = changed_since(newest)
        if later:
            print(f'== {n}: rerun it on this tree, or say which cut it measured: its newest source, {when(newest)}, '
                  f"came before {len(later)} commit{'' if len(later) == 1 else 's'} that changed more than docs, "
                  f'the first {later[-1][:90]}')
    return 1 if missing else 0


def selftest():
    import os, tempfile, io, contextlib, shutil
    said = lambda t: {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': t}]}}
    result = lambda body, i=None: {'type': 'user', 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': i, 'content': body}]}}
    ran = lambda i, inp: {'type': 'assistant', 'message': {'role': 'assistant', 'content': [{'type': 'tool_use', 'id': i, 'input': inp}]}}
    note = lambda kind, t: {'type': 'user', 'origin': {'kind': kind}, 'message': {'content': t}}
    fd, path = tempfile.mkstemp(suffix='.jsonl')
    rows = [
        result('growth 197% overall'),
        said('Posting 83% and $15.32'),
        ran('n1', {'command': 'numbers.py t.jsonl 83%'}), result("== 83%: in no output the session didn't write", 'n1'),
        note('task-notification', "    12\t== 83%: in no output the session didn't write"),  # its report, read back
        result('## Evidence\n\n**posting 83%** and $15.32'),  # its own words, read back from the PR
        ran('w1', {'file_path': 'pr.md', 'content': 'Fuzz held.\n16/16 tests\n| lcp | 820ms |'}),
        ran('r1', {'file_path': 'pr.md'}), result('     1\tFuzz held.\n     2\t16/16 tests\n     3\t| lcp | 820ms |', 'r1'),
        ran('c1', {'command': 'node -e "if (s.length>20000) big()"'}),
        result('seed 1, 20000 runs each'),  # muse-spaces: real output after an unrelated write
        ran('j1', {'command': 'jq .runs out.json'}), result('20000\n', 'j1'),  # bare, from a call that never had it
        ran('e2', {'command': 'echo 4.39:1'}), result('4.39:1', 'e2'),  # bare, from a call that did
        result('cache hit 97% of 120 calls'),
        result([{'type': 'text', 'text': 'tokens 61,280'}]),
        {'type': 'user', 'message': {'content': 'plain prompt with 1,280'}},
        note('peer', 'ran PACK=swain 16/16'),
        {'type': 'user', 'isCompactSummary': True, 'origin': {'kind': 'human'}, 'message': {'content': 'summary says 55%'}},
        {'type': 'attachment', 'attachment': {'type': 'queued_command', 'prompt': 'reader: 42 findings'}},
        result('      Tests  43 passed'), result('Tests  2 failed | 41 passed (43)'),  # and noise:
        result('STARTED Sat Nov  7 09:26:43 2026'), result('41- the tests below\n43- which merges main'),
        result('elapsed 0:43'), result('    43\tthe tests below'), result('total 43\ntests below'),
        result('run 7 old'), result('run 7 mid'), result('run 7 a'), result('run 7 new'),
        ran('e1', {'command': 'echo 61,280 97%'}), result('61,280 97%', 'e1'),  # what it just typed, printed back
        {**result('Error: 3 of 600 runs. The first:'), 'timestamp': '2026-11-29T05:41:07.120Z'},  # cel-605, an earlier cut
        {**result('first try: 0 of 1200 runs'), 'timestamp': '2026-11-29T05:30:00.000Z'},
        {**result('Tests  0 failed, 0 of 1,200 runs'), 'timestamp': '2026-11-29T07:00:00.000Z'},  # the final tree's rerun
        result('fuzz: 2 OUT OF 50 seeds'),
        ran('g1', {'command': f'python3 find.py {path} 600'}),
        {**result('2026-11-29T05:41:07 | Error: 3 of 600 runs', 'g1'), 'timestamp': '2026-11-29T06:46:06.000Z'},  # its record, read back
        ran('w2', {'file_path': '/j/tmp/find-x.py', 'content': f'rows = open({path!r})'}),
        ran('g2', {'command': 'python3 /j/tmp/find-x.py'}),  # the same, through a script that names it
        {**result('Error: 3 of 600 runs', 'g2'), 'timestamp': '2026-11-29T06:50:00.000Z'},
        {'type': 'api-request-blob', 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'content': 'Error: 3 of 600 runs'}]}},
        ran('n2', {'command': f'numbers.py {path} 5 && tail run.log'}), result('== 5: in no output\nrun.log: 9 of 9 passed', 'n2'),
    ]
    with os.fdopen(fd, 'w') as f:
        f.write('not json\n[]\n' + '\n'.join(json.dumps(r) for r in rows) + '\n')
    try:
        nums = ['97%', '61,280', '1,280', '$15.32', '83%', '42', '7', '16/16', '55%', '20000', '820', '4.39:1',
                '43', '43@test', '43@build']
        hits, echoes, _ = find(path, nums)
        assert hits['16/16'] == ['ran PACK=swain 16/16'], hits['16/16']   # another session; not its own file read back
        assert hits['820'] == [] and echoes['820'] == 1, hits['820']       # 820ms, from the file it wrote
        assert hits['55%'] == [], hits['55%']                              # a compaction summary is no source
        assert hits['97%'] == ['cache hit 97% of 120 calls'], hits['97%']  # not 197%, not the echo after
        assert hits['61,280'] == ['tokens 61,280'], hits['61,280']         # a block result
        assert hits['1,280'] == [], hits['1,280']                          # inside 61,280; a prompt isn't output
        assert hits['$15.32'] == [] and echoes['$15.32'], hits['$15.32']   # only ever its own
        assert hits['83%'] == [] and echoes['83%'] == 1, (hits['83%'], echoes['83%'])  # its PR read back; its reports skipped
        assert hits['20000'] == ['seed 1, 20000 runs each', '20000 '], hits['20000']  # an unrelated write blocks nothing
        assert hits['4.39:1'] == [] and echoes['4.39:1'] == 1, hits['4.39:1']
        assert hits['42'] == ['reader: 42 findings'], hits['42']           # a background report
        assert hits['7'] == ['run 7 mid', 'run 7 a', 'run 7 new'], hits['7']  # the newest three
        assert len(hits['43']) == 3 and 'Tests' not in ' '.join(hits['43']), hits['43']  # noise crowds it out
        assert hits['43@test'] == ['      Tests  43 passed', 'Tests  2 failed | 41 passed (43)'], hits['43@test']
        assert hits['43@build'] == [], hits['43@build']
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = main(['numbers.py', path, '97%', '83%'])
        assert rc == 1 and "83%: in no output the session didn't write, only its own words read back" in out.getvalue(), out.getvalue()
        with contextlib.redirect_stdout(io.StringIO()):
            assert main(['numbers.py', path, '97%', '42']) == 0
        with contextlib.redirect_stderr(io.StringIO()):
            assert main(['numbers.py', path, '43@e2e']) == 2 and main(['numbers.py', path, '@test']) == 2
        hits, _, _ = find(path, ['2/50', '9/9'])
        assert hits['2/50'] == ['fuzz: 2 OUT OF 50 seeds'] and hits['9/9'], hits   # any case; numbers.py chained with a real run
        for k in [k for k in os.environ if k.startswith('GIT_')]:
            del os.environ[k]  # a GIT_DIR would put the test's commits in another repo
        os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1')  # no signing, hooks or branch names of Pete's
        repo, here = tempfile.mkdtemp(), os.getcwd()
        git = lambda *a, at=None: subprocess.run(
            ['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *a], cwd=repo, check=True, capture_output=True,
            env={**os.environ, **({'GIT_AUTHOR_DATE': at, 'GIT_COMMITTER_DATE': at} if at else {})})
        try:
            git('init', '-q')
            for name, at, subject in (('a.ts', '2026-11-29T05:00:00Z', 'before'), ('a.ts', '2026-11-29T05:41:50Z', 'records the run'),
                                      ('a.ts', '2026-11-29T05:45:24Z', 'fix ears'), ('sub/notes.MD', '2026-11-29T06:08:26Z', 'docs'),
                                      ('specs/card.html', '2026-11-29T06:40:19Z', 'card'), ('specs/qa/a.png', '2026-11-29T06:41:00Z', 'shot')):
                os.makedirs(os.path.dirname(os.path.join(repo, name)), exist_ok=True)
                with open(os.path.join(repo, name), 'a') as f:
                    f.write(subject + '\n')
                git('add', name)
                git('commit', '-q', '-m', subject, at=at)
            fix = git('log', '-1', '--format=%h', 'HEAD~3').stdout.decode().strip()
            os.makedirs(os.path.join(repo, 'sub'), exist_ok=True)
            os.chdir(os.path.join(repo, 'sub'))  # a ship in a subfolder still sees the whole checkout
            with contextlib.redirect_stdout(io.StringIO()) as out:
                rc = main(['numbers.py', path, '3/600', '0/1200', '97%'])
        finally:
            os.chdir(here)
            shutil.rmtree(repo, ignore_errors=True)
        got = out.getvalue()
        assert rc == 0 and '== 3/600: [11-29 05:41 UTC] ...Error: 3 of 600 runs' in got, got   # n/m finds "n of m"
        assert got.count('== 3/600: [') == 1 and '[no time]' not in got.replace('97%: [no time]', ''), got  # no copies, no record read back
        assert ('== 3/600: rerun it on this tree, or say which cut it measured: its newest source, 11-29 05:41 UTC, '
                f'came before 1 commit that changed more than docs, the first {fix}, 11-29 05:45 UTC, fix ears') in got, got
        assert got.count('rerun it on this tree') == 1, got  # not 0/1,200 after the commits, not a time-less 97%
    finally:
        os.unlink(path)
    print('numbers selftest: ok')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
