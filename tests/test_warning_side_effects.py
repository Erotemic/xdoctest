"""
Regression tests for preserving warning side effects while recording warnings.

See: https://github.com/Erotemic/xdoctest/issues/169
"""

from __future__ import annotations

import warnings

import pytest

from xdoctest import doctest_example, utils


def test_custom_formatwarning_inside_doctest_is_called(capsys):
    """
    A doctest that monkeypatches warnings.formatwarning should still have
    its custom formatter invoked and its warning recorded in warn_list.
    """
    docsrc = utils.codeblock(
        """
        >>> import warnings
        >>> orig_fw = warnings.formatwarning
        >>> calls = []
        >>> def custom_fw(message, category, filename, lineno, line=None):
        ...     calls.append(str(message))
        ...     print('CUSTOM FORMATTER CALLED')
        ...     return f'CUSTOM: {category.__name__}: {message}\\n'
        >>> warnings.formatwarning = custom_fw
        >>> try:
        ...     warnings.warn('boom')
        ... finally:
        ...     warnings.formatwarning = orig_fw
        >>> print(f'calls={calls}')
        """
    )
    dtest = doctest_example.DocTest(docsrc=docsrc, callname='custom_fw_inside')
    result = dtest.run(verbose=0, on_error='return')
    captured = capsys.readouterr()

    assert result['passed'], result
    assert dtest.warn_list is not None
    assert [str(w.message) for w in dtest.warn_list] == ['boom']
    assert dtest.logged_stdout is not None
    stdout = ''.join(s for s in dtest.logged_stdout.values() if s)
    assert 'CUSTOM FORMATTER CALLED' in stdout
    assert "calls=['boom']" in stdout
    assert 'CUSTOM: UserWarning: boom' in captured.err


def test_custom_formatwarning_context_manager_pattern(capsys):
    """
    Mirror the WarningsWithTracebacks pattern from issue #169: patch
    warnings.formatwarning only inside a context manager.
    """
    docsrc = utils.codeblock(
        """
        >>> import warnings
        >>> class CustomFormatContext:
        ...     def __enter__(self):
        ...         self._orig = warnings.formatwarning
        ...         warnings.formatwarning = self._fmt
        ...         return self
        ...     def __exit__(self, exc_type, exc_val, exc_tb):
        ...         warnings.formatwarning = self._orig
        ...     def _fmt(self, message, category, filename, lineno, line=None):
        ...         print(f'SIDE_EFFECT:{message}')
        ...         return f'WRAPPED:{message}\\n'
        >>> warnings.warn('before')
        >>> with CustomFormatContext():
        ...     warnings.warn('inside')
        >>> warnings.warn('after')
        """
    )
    dtest = doctest_example.DocTest(docsrc=docsrc, callname='ctx_fw')
    result = dtest.run(verbose=0, on_error='return')
    captured = capsys.readouterr()

    assert result['passed'], result
    assert dtest.warn_list is not None
    assert [str(w.message) for w in dtest.warn_list] == [
        'before',
        'inside',
        'after',
    ]
    assert dtest.logged_stdout is not None
    stdout = ''.join(s for s in dtest.logged_stdout.values() if s)
    assert stdout == 'SIDE_EFFECT:inside\n'
    assert captured.err == 'WRAPPED:inside\n'


def test_custom_formatwarning_before_run_is_called_and_restored(
    monkeypatch, capsys
):
    """
    A custom warnings.formatwarning active before DocTest.run() should run
    during the doctest and remain installed afterwards.
    """
    seen: list[str] = []

    def custom_fw(message, category, filename, lineno, line=None):
        seen.append(str(message))
        return f'OUTER: {message}\n'

    monkeypatch.setattr(warnings, 'formatwarning', custom_fw)

    docsrc = utils.codeblock(
        """
        >>> import warnings
        >>> warnings.warn('hello')
        """
    )
    dtest = doctest_example.DocTest(docsrc=docsrc, callname='outer_fw')
    result = dtest.run(verbose=0, on_error='return')
    captured = capsys.readouterr()

    assert result['passed'], result
    assert seen == ['hello']
    assert captured.err == 'OUTER: hello\n'
    assert warnings.formatwarning is custom_fw
    assert dtest.warn_list is not None
    assert [str(w.message) for w in dtest.warn_list] == ['hello']


def test_default_formatwarning_does_not_write_stderr(capsys):
    """
    When warnings.formatwarning is not customized, warnings are recorded in
    dtest.warn_list without writing directly to stderr.
    """
    docsrc = utils.codeblock(
        """
        >>> import warnings
        >>> warnings.warn('quiet-stderr')
        """
    )
    dtest = doctest_example.DocTest(docsrc=docsrc, callname='default_fw')
    result = dtest.run(verbose=0, on_error='return')
    captured = capsys.readouterr()

    assert result['passed'], result
    assert captured.err == ''
    assert dtest.warn_list is not None
    assert [str(w.message) for w in dtest.warn_list] == ['quiet-stderr']


def test_custom_showwarning_before_run_is_called_and_restored(monkeypatch):
    """
    A custom warnings.showwarning active before DocTest.run() should still
    be invoked and remain installed after the doctest completes.
    """
    seen: list[str] = []

    def custom_sw(message, category, filename, lineno, file=None, line=None):
        seen.append(str(message))

    monkeypatch.setattr(warnings, 'showwarning', custom_sw)

    docsrc = utils.codeblock(
        """
        >>> import warnings
        >>> warnings.warn('captured')
        """
    )
    dtest = doctest_example.DocTest(docsrc=docsrc, callname='outer_sw')
    result = dtest.run(verbose=0, on_error='return')

    assert result['passed'], result
    assert seen == ['captured']
    assert warnings.showwarning is custom_sw
    assert dtest.warn_list is not None
    assert [str(w.message) for w in dtest.warn_list] == ['captured']


def test_nested_catch_warnings_remains_isolated(capsys):
    """
    An inner warnings.catch_warnings(record=True) inside the doctest should
    still intercept its own warnings without invoking an outer formatwarning.
    """
    docsrc = utils.codeblock(
        """
        >>> import warnings
        >>> orig_fw = warnings.formatwarning
        >>> calls = []
        >>> def custom_fw(message, category, filename, lineno, line=None):
        ...     calls.append(str(message))
        ...     return f'CUSTOM: {message}\\n'
        >>> warnings.formatwarning = custom_fw
        >>> try:
        ...     with warnings.catch_warnings(record=True) as inner:
        ...         warnings.warn('inner')
        ...     warnings.warn('outer')
        ... finally:
        ...     warnings.formatwarning = orig_fw
        >>> print(f'inner={[str(w.message) for w in inner]} calls={calls}')
        """
    )
    dtest = doctest_example.DocTest(docsrc=docsrc, callname='nested_catch')
    result = dtest.run(verbose=0, on_error='return')
    captured = capsys.readouterr()

    assert result['passed'], result
    assert dtest.warn_list is not None
    assert [str(w.message) for w in dtest.warn_list] == ['outer']
    assert dtest.logged_stdout is not None
    stdout = ''.join(s for s in dtest.logged_stdout.values() if s)
    assert stdout == "inner=['inner'] calls=['outer']\n"
    assert captured.err == 'CUSTOM: outer\n'
