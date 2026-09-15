"""Vendored copy of the fix-scio scripts.

`strip_answers.py` and `verify_answers_cli.py` are kept as close to upstream
(https://github.com/... / D:\1 Projects\fix-scio) as possible so fixes can be
pulled across by diffing. The only edit to `strip_answers.py` is guarding its
`sys.stdout` rebinding behind `if __name__ == "__main__"`, which a long-running
server process cannot tolerate.

Everything that adapts these to the API lives in `app/services/scio.py`.
"""
