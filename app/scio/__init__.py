"""The scio answer stripper: the scripts the API is built around.

`strip_answers.py` and `verify_answers_cli.py` started life as standalone CLIs
in a separate fix-scio project. This package is now their home, and they are
still runnable on their own:

    python -m app.scio.strip_answers --src TEST.pdf --total 66 --apply

Keep them that way. They carry the PDF knowledge and know nothing about HTTP,
so everything that adapts them to the API belongs in `app/services/scio.py`.
The one concession already made to being imported rather than run is guarding
`strip_answers.py`'s `sys.stdout` rebinding behind `if __name__ == "__main__"`,
which a long-running server process cannot tolerate.
"""
