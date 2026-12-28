"""
Adapted from the original `pytest/tests/test_doctest.py` module at:
    https://github.com/pytest-dev/pytest
    https://github.com/pytest-dev/pytest/blob/main/tests/test_doctest.py
"""

import shlex
import sys
from pathlib import Path

import _pytest._code
import pytest

from xdoctest import utils
from xdoctest.plugin import XDoctestItem, XDoctestModule, XDoctestTextfile

try:
    from packaging.version import parse as LooseVersion
except ImportError:
    from distutils.version import LooseVersion  # type: ignore

IS_GE_PY306 = sys.version_info[:2] >= (3, 6)
IS_GE_PY307 = sys.version_info[:2] >= (3, 7)

MODULE_NOT_FOUND_ERROR = 'ModuleNotFoundError' if IS_GE_PY306 else 'ImportError'


EXTRA_ARGS = ['-p', 'pytester', '-p', 'no:doctest', '--xdoctest-nocolor']

# Behavior has changed to not test text files by default
OLD_TEXT_ARGS = ['--xdoc-glob=*.txt']

# def print(text):
#     """ Hack so we can get stdout when debugging the plugin file """
#     import os
#     fpath = os.path.expanduser('~/plugin.stdout.txt')
#     with open(fpath, 'a') as file:
#         file.write(str(text) + '\n')


def explicit_testdir() -> object:
    r"""
    Explicitly constructs a testdir for use in IPython development
    Not used by any tests. We likely should just delete this, or add it to dev. q

    # https://xr.gs/2017/07/pytest-dynamic-runtime-fixtures-python3/
    https://stackoverflow.com/questions/45970572/how-to-get-a-pytest-fixture-interactively

    Ignore:
        python -c codeblock "
        import subprocess, grp
        import imp, inspect, textwrap, pprint, json, tempfile, string, lzma, bz2, shutil
        import glob, time, struct, bisect, pdb, platform, atexit, shlex,
        import sys
        s1 = set(sys.modules)
        import pytest
        s2 = set(sys.modules)
        print('\n'.join(sorted(s2 - s1)))
        "
    Ignore:
        >>> import sys
        >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
        >>> from test_plugin import *
    """
    # modpath = _modname_to_modpath_backup('pytest')
    # import pytest  # NOQA
    # import sys
    # if 'pytest' in sys.modules:
    #     for k in list(sys.modules):
    #         if k.startswith(('_pytest.', 'py.')):
    #             del sys.modules[k]
    #         elif k in {'_pytest', 'py'}:
    #             del sys.modules[k]
    # import _pytest
    # import _pytest.config
    # import _pytest.main
    # import _pytest.tmpdir
    # import _pytest.fixtures
    # import _pytest.runner
    # import _pytest.python
    # _pytest.config._preloadplugins()  # to populate pytest.* namespace so help(pytest) works
    import _pytest

    config = _pytest.config._prepareconfig(['-s'], plugins=['pytester'])  # type: ignore
    session = _pytest.main.Session(config)  # type: ignore

    _pytest.tmpdir.pytest_configure(config)  # type: ignore
    _pytest.fixtures.pytest_sessionstart(session)  # type: ignore
    _pytest.runner.pytest_sessionstart(session)  # type: ignore

    def func(testdir: pytest.Testdir) -> None:
        pass

    parent = _pytest.python.Module(  # type: ignore
        'parent', config=config, session=session, nodeid='myparent'
    )
    function = _pytest.python.Function(  # type: ignore
        'func',
        parent,
        callobj=func,
        config=config,
        session=session,
        originalname='func',
    )

    # Under the hood this does:
    # > function._request._fillfixtures()
    # > which does
    # > self = function._request
    # > argname = 'tmpdir_factory'
    # > self.getfixturevalue(argname)
    # > self._get_active_fixturedef(argname)
    # > self._getnextfixturedef(argname)
    # > fixturedefs = self._arg2fixturedefs.get(argname, None)
    # > self._compute_fixture_value(fixturedefs[0])
    if False:
        # This used to work, but now it doesn't
        _pytest.fixtures.fillfixtures(function)
        testdir = function.funcargs['testdir']
    else:
        # Now this is the hack
        self = function._request
        # argname = 'tmpdir_factory'
        argname = 'testdir'
        fixturedef = self._arg2fixturedefs.get(argname, None)[0]  # type: ignore
        fixturedef.scope = 'function'  # type: ignore
        self._compute_fixture_value(fixturedef)  # type: ignore
        testdir = fixturedef.cached_result[0]  # type: ignore

    # from _pytest.compat import _setup_collect_fakemodule
    # _setup_collect_fakemodule()
    return testdir


class TestXDoctestActivation:
    @pytest.mark.parametrize(
        ('flags', 'load'),
        [
            ('', False),
            ('--xdoc', True),
            ('--doctest-modules', False),
            ('--doctest-modules --xdoctest', True),
        ],
    )
    def test_xdoctest_cli_activation(
        self, request, flags: str, load: bool
    ) -> None:
        """
        Activate `xdoctest` via command-line arguments.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestActivation::test_xdoctest_cli_activation
        """
        self._check_activation(request, flags, load)

    def test_xdoctest_config_activation(self, request) -> None:
        """
        Activate `xdoctest` via config file.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestActivation::test_xdoctest_config_activation
        """
        self._get_tester(request).makeini("""
        [pytest]
        addopts = '--xdoctest'
        """)
        self._check_activation(request, '', True)

    def test_xdoctest_explicit_suppression(self, request) -> None:
        """
        Deactivate `xdoctest` via explicitly unloading the plugin on the
        command line.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestActivation::test_xdoctest_explicit_suppression
        """
        pdt_namespace_before = self._get_pytest_doctest_module_dict()
        try:
            with pytest.raises(pytest.UsageError):
                # Can't parse the `--xdoc` flag with `xdoctest` disabled
                self._check_activation(request, '--xdoc -p no:xdoctest', False)
        finally:
            # Check that `_pytest.doctest` is untouched
            pdt_namespace_after = self._get_pytest_doctest_module_dict()
            assert pdt_namespace_before == pdt_namespace_after

    def _check_activation(self, request, flags, load) -> None:
        """
        Check that if :py:mod:`xdoctest.plugin` is ``load``-ed,
        :py:mod:`_pytest.doctest` is unloaded but otherwise untouched.
        """
        pdt_namespace_before = self._get_pytest_doctest_module_dict()
        try:
            config = self._get_tester(request).parseconfigure(
                *shlex.split(flags)
            )
            manager = config.pluginmanager
            # When `--xdoctest` is set, it unsets other doctest plugins
            if load:
                assert manager.get_plugin('doctest') is None
        finally:
            # Also check that `_pytest.doctest` is untouched
            pdt_namespace_after = self._get_pytest_doctest_module_dict()
            assert pdt_namespace_before == pdt_namespace_after

    @staticmethod
    def _get_tester(request):
        try:
            from pytest import FixtureLookupError
        except ImportError:  # Version < 6.0
            from _pytest.fixtures import FixtureLookupError

        try:
            return request.getfixturevalue('pytester')
        except FixtureLookupError:
            return request.getfixturevalue('testdir')

    @staticmethod
    def _get_pytest_doctest_module_dict():
        from _pytest import doctest

        return dict(vars(doctest))


class TestXDoctest:
    def test_collect_testtextfile(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_collect_testtextfile
        """
        w = testdir.maketxtfile(whatever='')
        checkfile = testdir.maketxtfile(
            test_something="""
            alskdjalsdk
            >>> i = 5
            >>> i-1
            4
        """
        )

        for x in (testdir.tmpdir, checkfile):
            items, reprec = testdir.inline_genitems(
                x, '--xdoc-glob', '*.txt', *EXTRA_ARGS
            )
            assert len(items) == 1
            assert isinstance(items[0], XDoctestItem)
            assert isinstance(items[0].parent, XDoctestTextfile)
        # Empty file has no items.
        items, reprec = testdir.inline_genitems(w)
        assert len(items) == 0

    def test_collect_module_empty(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_collect_module_empty
        """
        path = testdir.makepyfile(whatever='#')
        for p in (path, testdir.tmpdir):
            items, reprec = testdir.inline_genitems(p, '--xdoctest-modules')
            assert len(items) == 0

    @pytest.mark.parametrize('import_mode', ['prepend', 'append', 'importlib'])
    def test_nested_module_import_path(
        self, testdir: pytest.Testdir, import_mode: str
    ) -> None:
        nested = testdir.tmpdir.mkdir('nested')
        module = nested.join('example_module.py')
        path_check = {
            'prepend': 'sys.path[0] == module_dir',
            'append': 'sys.path[-1] == module_dir',
            'importlib': 'module_dir not in sys.path',
        }[import_mode]
        module.write(
            '"""\n'
            '>>> import sys\n'
            '>>> from pathlib import Path\n'
            '>>> module_dir = str(Path(__file__).parent)\n'
            f'>>> assert {path_check}\n'
            '"""\n'
        )

        result = testdir.runpytest_subprocess(
            nested, '--xdoctest-modules', f'--import-mode={import_mode}'
        )
        result.assert_outcomes(passed=1)

    def test_simple_doctestfile(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_simple_doctestfile

        Ignore:
            >>> import sys
            >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
            >>> from test_plugin import *
            >>> testdir = explicit_testdir()
        """
        p = testdir.maketxtfile(
            test_doc="""
            >>> x = 1
            >>> x == 1
            False
        """
        )
        reprec = testdir.inline_run(p, *(EXTRA_ARGS + OLD_TEXT_ARGS))
        reprec.assertoutcome(failed=1)

    def test_new_pattern(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_new_pattern
        """
        p = testdir.maketxtfile(
            xdoc="""
            >>> x = 1
            >>> x == 1
            False
        """
        )
        reprec = testdir.inline_run(
            p, '--xdoctest-glob=x*.txt', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(failed=1)

    def test_multiple_patterns(self, testdir: pytest.Testdir) -> None:
        """Test support for multiple --xdoctest-glob arguments (#1255).

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_multiple_patterns
        """
        testdir.maketxtfile(
            xdoc="""
            >>> 1
            1
        """
        )
        testdir.makefile(
            '.foo',
            test="""
            >>> 1
            1
        """,
        )
        testdir.maketxtfile(
            test_normal="""
            >>> 1
            1
        """
        )
        expected = set(['xdoc.txt', 'test.foo', 'test_normal.txt'])
        assert set(x.basename for x in testdir.tmpdir.listdir()) == expected
        args = ['--xdoctest-glob=xdoc*.txt', '--xdoctest-glob=*.foo', '-s']
        result = testdir.runpytest(*(args + EXTRA_ARGS))
        result.stdout.fnmatch_lines(
            [
                '*test.foo *',
                '*xdoc.txt *',
                '*2 passed*',
            ]
        )
        result = testdir.runpytest(
            *(EXTRA_ARGS + ['--xdoc-glob=test_normal.txt'])
        )
        result.stdout.fnmatch_lines(
            [
                '*test_normal.txt*',
                '*1 passed*',
            ]
        )

    if LooseVersion(pytest.__version__) < LooseVersion('6.2.1'):

        @pytest.mark.parametrize(
            '   test_string,    encoding',
            [('foo', 'ascii'), ('öäü', 'latin1'), ('öäü', 'utf-8')],
        )
        def test_encoding(self, testdir, test_string, encoding) -> None:
            """Test support for xdoctest_encoding ini option.

            CommandLine:
                pytest tests/test_plugin.py::TestXDoctest::test_encoding -s -v
            """
            testdir.makeini(
                """
                [pytest]
                xdoctest_encoding={0}
            """.format(encoding)
            )
            doctest = """
                >>> u"{0}"
                {1}
            """.format(test_string, repr(test_string))

            print(doctest)
            testdir._makefile('.txt', [doctest], {}, encoding=encoding)

            result = testdir.runpytest(
                '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
            )

            result.stdout.fnmatch_lines(
                [
                    '*1 passed*',
                ]
            )
    else:

        @pytest.mark.parametrize(
            '   test_string,    encoding',
            [('foo', 'ascii'), ('öäü', 'latin1'), ('öäü', 'utf-8')],
        )
        def test_encoding(self, pytester, test_string, encoding) -> None:
            """Test support for doctest_encoding ini option."""
            pytester.makeini(
                """
                [pytest]
                xdoctest_encoding={}
            """.format(encoding)
            )
            doctest = """
                >>> "{}"
                {}
            """.format(test_string, repr(test_string))
            fn = pytester.path / 'test_encoding.txt'
            fn.write_text(doctest, encoding=encoding)

            result = pytester.runpytest(
                '--xdoctest', *(EXTRA_ARGS + OLD_TEXT_ARGS)
            )

            result.stdout.fnmatch_lines(['*1 passed*'])

    def test_xdoctest_options(self, testdir: pytest.Testdir) -> None:
        """Test support for xdoctest_encoding ini option.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_xdoctest_options
        """
        # Add command line that skips all doctests by default
        testdir.makeini("""
            [pytest]
            addopts= --xdoc-options=SKIP
        """)
        p = testdir.makepyfile('''
            def add_one(x):
                """
                >>> add_one(1)
                2
                """
                return x + 1
        ''')
        reprec = testdir.inline_run(p, '--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(skipped=1, failed=0, passed=0)

    def test_cli_requires_default_is_local_to_each_example(
        self, testdir: pytest.Testdir
    ) -> None:
        p = testdir.makepyfile('''
            def first():
                """
                >>> # xdoctest: -REQUIRES(--ExampleFlag)
                >>> assert True
                """

            def second():
                """
                >>> assert False, 'the first example must not clear my requirement'
                """
        ''')
        reprec = testdir.inline_run(
            p, '--xdoctest-modules', '--xdoctest-options=+REQUIRES(--ExampleFlag)',
            *EXTRA_ARGS,
        )
        reprec.assertoutcome(skipped=1, failed=0, passed=1)

    def test_cli_requires_multiple_arguments(
        self, testdir: pytest.Testdir, monkeypatch
    ) -> None:
        monkeypatch.setenv('XDOCTEST_MODE', 'MixedCase')
        p = testdir.makepyfile('''
            def example():
                """
                >>> # xdoctest: -REQUIRES(--missing)
                >>> print('a b')
                ab
                """
        ''')
        reprec = testdir.inline_run(
            p, '--xdoctest-modules',
            '--xdoc-options=+REQUIRES(--missing,env:XDOCTEST_MODE==MixedCase),+IGNORE_WHITESPACE',
            *EXTRA_ARGS,
        )
        reprec.assertoutcome(skipped=0, failed=0, passed=1)

    def test_xdoctest_require_want_addopts(self, testdir: pytest.Testdir) -> None:
        """Test enabling REQUIRE_WANT through generic pytest options.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_xdoctest_require_want_addopts
        """
        testdir.makeini("""
            [pytest]
            addopts= --xdoctest-options=REQUIRE_WANT
        """)
        p = testdir.makepyfile('''
            def say_foo():
                """
                >>> print('foo')
                """
                return None
        ''')
        reprec = testdir.inline_run(p, '--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(skipped=0, failed=1, passed=0)

    def test_xdoctest_require_want_local_override(
        self, testdir: pytest.Testdir
    ) -> None:
        """A local directive can relax a run-wide REQUIRE_WANT default."""
        testdir.makeini("""
            [pytest]
            addopts= --xdoctest-options=REQUIRE_WANT
        """)
        p = testdir.makepyfile('''
            def say_foo():
                """
                >>> print('foo')  # xdoctest: -REQUIRE_WANT
                """
                return None
        ''')
        reprec = testdir.inline_run(p, '--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(skipped=0, failed=0, passed=1)

    def test_doctest_unexpected_exception(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_unexpected_exception

        Ignore:
            >>> import sys
            >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
            >>> from test_plugin import *
            >>> testdir = explicit_testdir()
            >>> self = TestXDoctest()
            >>> self.test_doctest_unexpected_exception(testdir)
        """
        # import sys
        # try:
        #     i = 0
        #     0 / i
        # except Exception as ex:
        #     exc_info = sys.exc_info()
        # import traceback
        # traceback.format_exception(*exc_info)

        testdir.maketxtfile("""
            >>> i = 0
            >>> 0 / i
            2
        """)
        result = testdir.runpytest(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        # print('<stdout>')
        # print('\n'.join(result.stdout.lines))
        # print('</stdout>')

        result.stdout.fnmatch_lines(
            [
                '*>>> i = 0*',
                '*>>> 0 / i*',
            ]
        )

        # result.stdout.fnmatch_lines([
        #     "*unexpected_exception*",
        #     "*>>> i = 0*",
        #     "*>>> 0 / i*",
        #     "*FAILED*ZeroDivision*",
        # ])

    def test_doctest_property_lineno(self, testdir: pytest.Testdir) -> None:
        """
        REPLACES: test_doctest_linedata_missing
        REASON: Static parsing means we do know this line number.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_property_lineno -v -s
        """
        testdir.tmpdir.join(Path('hello.py')).write(
            _pytest._code.Source(
                utils.codeblock(
                    """
            class Fun:
                @property
                def test(self):
                    '''
                    >>> a = 1
                    >>> 1 / 0
                    '''
            """
                )
            )
        )
        result = testdir.runpytest('--xdoctest-modules', *EXTRA_ARGS)
        print('\n'.join(result.stdout.lines))
        result.stdout.fnmatch_lines(
            [
                '*REASON: ZeroDivisionError*',
                '*line 2*',
                '*line 6*',
                '*1 >>> a = 1*',
                '*2 >>> 1 / 0*',
                '*ZeroDivision*',
                '*1 failed*',
            ]
        )

    def test_doctest_property_lineno_freeform(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        REPLACES: test_doctest_linedata_missing
        REASON: Static parsing means we do know this line number.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_property_lineno_freeform -v -s
        """
        testdir.tmpdir.join(Path('hello.py')).write(
            _pytest._code.Source(
                utils.codeblock(
                    """
            class Fun:
                @property
                def test(self):
                    '''
                    one line docs

                    Example:
                        >>> a = 1
                        >>> 1 / 0
                    '''
            """
                )
            )
        )
        result = testdir.runpytest(
            '--xdoctest-modules', '--xdoc-style=freeform', *EXTRA_ARGS
        )
        print('\n'.join(result.stdout.lines))
        result.stdout.fnmatch_lines(
            [
                '* REASON: ZeroDivisionError',
                '*line 2*',
                '*line 9*',
                '*1 >>> a = 1*',
                '*2 >>> 1 / 0*',
                '*ZeroDivision*',
                '*1 failed*',
            ]
        )

    def test_doctest_property_lineno_google(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        REPLACES: test_doctest_linedata_missing
        REASON: Static parsing means we do know this line number.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_property_lineno_google -v -s
        """
        testdir.tmpdir.join(Path('hello.py')).write(
            _pytest._code.Source(
                utils.codeblock(
                    """
            class Fun:
                @property
                def test(self):
                    '''
                    one line docs

                    Example:
                        >>> a = 1
                        >>> 1 / 0
                    '''
            """
                )
            )
        )
        result = testdir.runpytest(
            '--xdoctest-modules', '--xdoc-style=google', *EXTRA_ARGS
        )
        print('\n'.join(result.stdout.lines))
        result.stdout.fnmatch_lines(
            [
                '* REASON: ZeroDivisionError',
                '*line 2*',
                '*line 9*',
                '*1 >>> a = 1*',
                '*2 >>> 1 / 0*',
                '*ZeroDivision*',
                '*1 failed*',
            ]
        )

    def test_doctest_property_lineno_google_v2(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        REPLACES: test_doctest_linedata_missing
        REASON: Static parsing means we do know this line number.

        At one point in xdoctest history this test failed while the other
        version passed

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_property_lineno_google_v2 -v -s
        """
        testdir.tmpdir.join(Path('hello.py')).write(
            _pytest._code.Source(
                utils.codeblock(
                    """
            class Fun:
                @property
                def test(self):
                    '''
                    Example:

                        >>> a = 1
                        >>> 1 / 0
                    '''
            """
                )
            )
        )
        result = testdir.runpytest(
            '--xdoctest-modules', '--xdoc-style=google', *EXTRA_ARGS
        )
        print('\n'.join(result.stdout.lines))
        result.stdout.fnmatch_lines(
            [
                '* REASON: ZeroDivisionError',
                '*line 3*',
                '*line 8*',
                '*2 >>> a = 1*',
                '*3 >>> 1 / 0*',
                '*ZeroDivision*',
                '*1 failed*',
            ]
        )

    def test_docstring_show_entire_doctest(
        self, testdir: pytest.Testdir
    ) -> None:
        """Test that we show the entire doctest when there is a failure

        REPLACES: test_docstring_context_around_error
        REPLACES: test_docstring_context_around_error

        # XDOCTEST DOES NOT SHOW NON-SOURCE CONTEXT

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_docstring_show_entire_doctest
        """
        testdir.makepyfile(
            utils.codeblock(
                '''
            def foo():
                """
                Example:
                    >>> x = 4
                    >>> x = 5 + x
                    >>> x = 6 + x
                    >>> x = 7 + x
                    >>> x
                    22
                    >>> x = 8 + x
                    >>> x = 9 + x
                    >>> x = 10 + x
                    >>> x = 11 + x
                    >>> x = 12 + x
                    >>> x
                    42

                text-line-after
                """
            '''
            )
        )
        result = testdir.runpytest('--xdoctest-modules', *EXTRA_ARGS)
        result.stdout.fnmatch_lines(
            [
                '* 1 >>> x = 4*',
                '* 2 >>> x = 5 + x*',
                '* 3 >>> x = 6 + x*',
                '* 4 >>> x = 7 + x*',
                '* 5 >>> x*',
                '* 7 >>> x = 8 + x*',
                '* 8 >>> x = 9 + x*',
                '* 9 >>> x = 10 + x*',
                '*10 >>> x = 11 + x*',
                '*11 >>> x = 12 + x*',
                '*12 >>> x*',
                'Expected:',
                '    42',
                'Got:',
                '    72',
            ]
        )
        # non-source lines should be trimmed out
        assert 'Example:' not in result.stdout.str()
        assert 'text-line-after' not in result.stdout.str()

    def test_doctest_unex_importerror_only_txt(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_unex_importerror_only_txt
        """
        testdir.maketxtfile("""
            >>> import asdalsdkjaslkdjasd
        """)
        result = testdir.runpytest(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        # xdoctest is never executed because of error during hello.py collection
        result.stdout.fnmatch_lines(
            [
                '*>>> import asdals*',
                '*{e}: No module named *asdal*'.format(
                    e=MODULE_NOT_FOUND_ERROR
                ),
            ]
        )

    def test_doctest_unex_importerror_with_module(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CHANGES:
            No longer fails during collection because we're doing
            static-parsing baby!

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_unex_importerror_with_module
        """
        testdir.tmpdir.join(Path('hello.py')).write(
            _pytest._code.Source("""
            import asdalsdkjaslkdjasd
        """)
        )
        testdir.maketxtfile("""
            >>> import hello
        """)
        # because python is not started from this dir, it cant find the hello
        # module in the temporary dir without adding it to the path
        import os
        import sys

        cwd = os.getcwd()
        sys.path.append(cwd)
        result = testdir.runpytest(
            '--xdoctest-modules', '-s', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        result.stdout.fnmatch_lines(
            [
                '*1 >>> import hello*',
                '*{e}: No module named *asdals*'.format(
                    e=MODULE_NOT_FOUND_ERROR
                ),
                # "*Interrupted: 1 errors during collection*",
            ]
        )
        sys.path.pop()

    @pytest.mark.skip('pytest 3.7.0 broke this. Not sure why')
    def test_doctestmodule_external_and_issue116(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctestmodule_external_and_issue116

        Ignore:
            cd ~/code/xdoctest/tests/data
            pytest --xdoctest-modules -p pytester -p no:doctest --xdoctest-nocolor

            pip install pytest==3.6.3
            pytest tests/test_plugin.py::TestXDoctest::test_doctestmodule_external_and_issue116

            pip install pytest==3.6.4
            pytest tests/test_plugin.py::TestXDoctest::test_doctestmodule_external_and_issue116

            pip install pytest==3.7.0
            pytest tests/test_plugin.py::TestXDoctest::test_doctestmodule_external_and_issue116

            This was working on pytest-3.6.4
            It now fails on on pytest-3.7.0

        Ignore:
            >>> import sys
            >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
            >>> from test_plugin import *
            >>> testdir = explicit_testdir()
            >>> self = TestXDoctest()
            >>> self.test_doctestmodule_external_and_issue116(testdir)
        """
        p = testdir.mkpydir('hello_2')
        p.join(Path('__init__.py')).write(
            _pytest._code.Source("""
            def somefunc():
                '''
                    >>> i = 0
                    >>> i + 1
                    2
                '''
        """)
        )

        result = testdir.runpytest(p, '--xdoctest-modules', *EXTRA_ARGS)
        result.stdout.fnmatch_lines(
            [
                '*1 *>>> i = 0',
                '*2 *>>> i + 1',
                '**',
                '*Expected:',
                '*    2',
                '*Got:',
                '*    1',
                '**',
                '*:6: GotWantException',
            ]
        )

    def test_txtfile_failing(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_txtfile_failing -s
        """
        p = testdir.maketxtfile("""
            >>> i = 0
            >>> i + 1
            2
        """)
        result = testdir.runpytest(
            p, '--xdoctest-modules', '-s', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        result.stdout.fnmatch_lines(
            [
                '*1 >>> i = 0',
                '*2 >>> i + 1',
                '**',
                'Expected:',
                '    2',
                'Got:',
                '    1',
                '**',
                '*test_txtfile_failing.txt:3: GotWantException',
            ]
        )

    def test_txtfile_with_fixtures(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_txtfile_with_fixtures
        """
        p = testdir.maketxtfile("""
            >>> dir = getfixture('tmpdir')
            >>> type(dir).__name__
            'LocalPath'
        """)
        reprec = testdir.inline_run(
            p, '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=1)

    def test_txtfile_with_usefixtures_in_ini(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_txtfile_with_usefixtures_in_ini
        """
        testdir.makeini("""
            [pytest]
            usefixtures = myfixture
        """)
        testdir.makeconftest("""
            import pytest
            @pytest.fixture
            def myfixture(monkeypatch):
                monkeypatch.setenv("HELLO", "WORLD")
        """)

        p = testdir.maketxtfile("""
            >>> import os
            >>> os.environ["HELLO"]
            'WORLD'
        """)
        reprec = testdir.inline_run(
            p, '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=1)

    def test_ignored_whitespace(self, testdir: pytest.Testdir) -> None:
        testdir.makeini("""
            [pytest]
            doctest_optionflags = ELLIPSIS NORMALIZE_WHITESPACE
        """)
        p = testdir.makepyfile("""
            class MyClass:
                '''
                >>> a = "foo    "
                >>> print(a)
                foo
                '''
                pass
        """)
        reprec = testdir.inline_run(p, '--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(passed=1)

    def test_ignored_whitespace_glob(self, testdir: pytest.Testdir) -> None:
        testdir.makeini("""
            [pytest]
            doctest_optionflags = ELLIPSIS NORMALIZE_WHITESPACE
        """)
        p = testdir.maketxtfile(
            xdoc="""
            >>> a = "foo    "
            >>> print(a)
            foo
        """
        )
        reprec = testdir.inline_run(
            p, '--xdoctest-glob=x*.txt', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=1)

    def test_contains_unicode(self, testdir: pytest.Testdir) -> None:
        """Fix internal error with docstrings containing non-ascii characters.

        pytest tests/test_plugin.py -k test_contains_unicode
        """
        testdir.makepyfile('''
            # encoding: utf-8
            def foo():
                """
                >>> name = 'с' # not letter 'c' but instead Cyrillic 's'.
                'anything'
                """
        ''')
        result = testdir.runpytest('--xdoctest-modules', *EXTRA_ARGS)
        result.stdout.fnmatch_lines(
            [
                'Got nothing',
                '* 1 failed*',
            ]
        )

    def test_junit_report_for_doctest(self, testdir: pytest.Testdir) -> None:
        """
        #713: Fix --junit-xml option when used with --xdoctest-modules.
        """
        p = testdir.makepyfile("""
            def foo():
                '''
                >>> 1 + 1
                3
                '''
                pass
        """)
        reprec = testdir.inline_run(
            p, '--xdoctest-modules', '--junit-xml=junit.xml'
        )
        reprec.assertoutcome(failed=1)

    def test_unicode_doctest_module(self, testdir: pytest.Testdir) -> None:
        """
        Test case for issue 2434: DecodeError on Python 2 when xdoctest docstring
        contains non-ascii characters.

        pytest -rsxX -p pytester tests/test_plugin.py::TestXDoctest::test_unicode_doctest_module

        """
        p = testdir.makepyfile(
            test_unicode_doctest_module="""

            def fix_bad_unicode(text):
                '''
                    >>> print(fix_bad_unicode('Ãºnico'))
                    único
                '''
                return "único"
        """
        )
        result = testdir.runpytest(p, '--xdoctest-modules', *EXTRA_ARGS)
        result.stdout.fnmatch_lines(['* 1 passed*'])

    def test_xdoctest_multiline_list(self, testdir: pytest.Testdir) -> None:
        """
        pytest tests/test_plugin.py -k test_xdoctest_multiline_list
        """
        p = testdir.maketxtfile(
            test_xdoctest_multiline_string="""
            .. xdoctest::

                >>> x = [1, 2, 3,
                >>>      4, 5, 6]
                >>> print(len(x))
                6
        """
        )
        result = testdir.runpytest(p, '--xdoctest-modules', *EXTRA_ARGS)
        result.stdout.fnmatch_lines(['* 1 passed*'])

    def test_xdoctest_multiline_string(self, testdir: pytest.Testdir) -> None:
        """
        pytest -rsxX -p pytester tests/test_plugin.py::TestXDoctest::test_xdoctest_multiline_string
        """
        import textwrap

        p = testdir.maketxtfile(
            test_xdoctest_multiline_string=textwrap.dedent(
                """
            .. xdoctest::

                # Old way
                >>> print('''
                ... It would be nice if we didnt have to deal with prefixes
                ... in multiline strings.
                ... '''.strip())
                It would be nice if we didnt have to deal with prefixes
                in multiline strings.

                # New way
                >>> print('''
                    Multiline can now be written without prefixes.
                    Editing them is much more natural.
                    '''.strip())
                Multiline can now be written without prefixes.
                Editing them is much more natural.

                # This is ok too
                >>> print('''
                >>> Just prefix everything with >>> and the xdoctest should work
                >>> '''.strip())
                Just prefix everything with >>> and the xdoctest should work
            """
            ).lstrip()
        )
        result = testdir.runpytest(
            p, '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        result.stdout.fnmatch_lines(['* 1 passed*'])

    def test_xdoctest_trycatch(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest -rsxX -p pytester tests/test_plugin.py::TestXDoctest::test_xdoctest_trycatch
        """
        p = testdir.maketxtfile(
            test_xdoctest_multiline_string="""
            .. xdoctest::

                # Old way
                >>> try:
                ...     print('foo')
                ... except Exception as ex:
                ...     print('baz')
                ... else:
                ...     print('bar')
                foo
                bar

                # New way
                >>> try:
                >>>     print('foo')
                >>> except Exception as ex:
                >>>     print('baz')
                >>> else:
                >>>     print('bar')
                foo
                bar
        """
        )
        result = testdir.runpytest(
            p, '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        result.stdout.fnmatch_lines(['* 1 passed*'])

    def test_xdoctest_functions(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest -rsxX -p pytester tests/test_plugin.py::TestXDoctest::test_xdoctest_functions
        """
        p = testdir.maketxtfile(
            test_xdoctest_multiline_string="""
            .. xdoctest::

                # Old way
                >>> def func():
                ...     print('before doctests were nice for the regex parser')
                >>> func()
                before doctests were nice for the regex parser

                # New way
                >>> def func():
                >>>     print('now the ast parser makes doctests nice for us')
                >>> func()
                now the ast parser makes doctests nice for us
        """
        )
        result = testdir.runpytest(
            p, '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        result.stdout.fnmatch_lines(['* 1 passed*'])

    def test_stdout_capture_no(self, testdir: pytest.Testdir) -> None:
        """
        Test for xdoctest#3

        pytest -rsxX -p pytester tests/test_plugin.py::TestXDoctest::test_stdout_capture_no

        Ignore:
            >>> import sys
            >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
            >>> from test_plugin import *
            >>> testdir = explicit_testdir()

        """
        p = testdir.makepyfile(
            test_unicode_doctest_module='''
            def foo():
                """
                Example:
                    >>> foo()
                    >>> print('in-doctest-print')
                """
                print('in-func-print')
        '''
        )
        result = testdir.runpytest(
            p, '-s', '--xdoctest-modules', '--xdoctest-verbose=3', *EXTRA_ARGS
        )
        result.stdout.fnmatch_lines(['in-doctest-print'])
        result.stdout.fnmatch_lines(['in-func-print'])

    def test_stdout_capture_yes(self, testdir: pytest.Testdir) -> None:
        """
        Test for xdoctest#3

        pytest -rsxX -p pytester tests/test_plugin.py::TestXDoctest::test_stdout_capture_yes
        """
        p = testdir.makepyfile(
            test_unicode_doctest_module='''
            def foo():
                """
                Example:
                    >>> foo()
                    >>> print('in-doctest-print')
                """
                print('in-func-print')
        '''
        )
        result = testdir.runpytest(p, '--xdoctest-modules', *EXTRA_ARGS)
        assert all(
            'in-doctest-print' not in line for line in result.stdout.lines
        )
        assert all('in-func-print' not in line for line in result.stdout.lines)


class TestXDoctestModuleLevel:
    def test_doctestmodule(self, testdir: pytest.Testdir) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestModuleLevel::test_doctestmodule

        Ignore:
            >>> import sys
            >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
            >>> from test_plugin import *
            >>> testdir = explicit_testdir()
            >>> self = TestXDoctest()
        """
        p = testdir.makepyfile("""
            '''
                >>> x = 1
                >>> x == 1
                False

            '''
        """)
        reprec = testdir.inline_run(p, '--xdoctest-modules')
        # print(reprec.stdout.str())
        # print(reprec.listoutcomes())
        reprec.assertoutcome(failed=1)

    def test_collect_module_single_modulelevel_doctest(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestModuleLevel::test_collect_module_single_modulelevel_doctest

        Ignore:
            >>> import sys
            >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
            >>> from test_plugin import *
            >>> testdir = explicit_testdir()
            >>> self = TestXDoctestModuleLevel()
        """
        path = testdir.makepyfile(whatever='""">>> pass"""')
        for p in (path, testdir.tmpdir):
            items, reprec = testdir.inline_genitems(p, '--xdoc', *EXTRA_ARGS)
            assert len(items) == 1
            assert isinstance(items[0], XDoctestItem)
            assert isinstance(items[0].parent, XDoctestModule)

    def test_collect_module_two_doctest_one_modulelevel(
        self, testdir: pytest.Testdir
    ) -> None:
        path = testdir.makepyfile(
            whatever="""
            '>>> x = None'
            def my_func():
                ">>> magic = 42 "
        """
        )
        for p in (path, testdir.tmpdir):
            items, reprec = testdir.inline_genitems(p, '--xdoc', *EXTRA_ARGS)
            assert len(items) == 2
            assert isinstance(items[0], XDoctestItem)
            assert isinstance(items[1], XDoctestItem)
            assert isinstance(items[0].parent, XDoctestModule)
            assert items[0].parent is items[1].parent

    def test_collect_module_two_doctest_no_modulelevel(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestModuleLevel::test_collect_module_two_doctest_no_modulelevel

        Ignore:
            >>> import sys
            >>> sys.path.append('/home/joncrall/code/xdoctest/tests')
            >>> from test_plugin import *
            >>> testdir = explicit_testdir()
            >>> self = TestXDoctestModuleLevel()
        """
        path = testdir.makepyfile(
            whatever="""
            '# Empty'
            def my_func():
                ">>> magic = 42 "
            def not_useful():
                '''
                # This is a function
                # >>> # it doesn't have any xdoctest
                '''
            def another():
                '''
                # This is another function
                >>> import os # this one does have a xdoctest
                '''
        """
        )
        for p in (path, testdir.tmpdir):
            items, reprec = testdir.inline_genitems(p, '--xdoc', *EXTRA_ARGS)
            print('reprec = {!r}'.format(reprec))
            print('items = {!r}'.format(items))
            assert len(items) == 2
            assert isinstance(items[0], XDoctestItem)
            assert isinstance(items[1], XDoctestItem)
            assert isinstance(items[0].parent, XDoctestModule)
            assert items[0].parent is items[1].parent


class TestLiterals:
    @pytest.mark.parametrize('config_mode', ['ini', 'comment'])
    @pytest.mark.skip('bytes are not supported yet')
    def test_allow_unicode(self, testdir, config_mode) -> None:
        """Test that doctests which output unicode work in all python versions
        tested by pytest when the ALLOW_UNICODE option is used (either in
        the ini file or by an inline comment).
        """
        if config_mode == 'ini':
            testdir.makeini("""
            [pytest]
            doctest_optionflags = ALLOW_UNICODE
            """)
            comment = ''
        else:
            comment = '#xdoctest: +ALLOW_UNICODE'

        testdir.maketxtfile(
            test_doc="""
            >>> b'12'.decode('ascii') {comment}
            '12'
        """.format(comment=comment)
        )
        testdir.makepyfile(
            foo="""
            def foo():
              '''
              >>> b'12'.decode('ascii') {comment}
              '12'
              '''
        """.format(comment=comment)
        )
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=2)

    @pytest.mark.parametrize('config_mode', ['ini', 'comment'])
    @pytest.mark.skip('bytes are not supported yet')
    def test_allow_bytes(self, testdir, config_mode) -> None:
        """Test that doctests which output bytes work in all python versions
        tested by pytest when the ALLOW_BYTES option is used (either in
        the ini file or by an inline comment)(#1287).
        """
        if config_mode == 'ini':
            testdir.makeini("""
            [pytest]
            doctest_optionflags = ALLOW_BYTES
            """)
            comment = ''
        else:
            comment = '#xdoctest: +ALLOW_BYTES'

        testdir.maketxtfile(
            test_doc="""
            >>> b'foo'  {comment}
            'foo'
        """.format(comment=comment)
        )
        testdir.makepyfile(
            foo="""
            def foo():
              '''
              >>> b'foo'  {comment}
              'foo'
              '''
        """.format(comment=comment)
        )
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=2)

    @pytest.mark.skip('bytes are not supported yet')
    def test_unicode_string(self, testdir: pytest.Testdir) -> None:
        """Test that doctests which output unicode fail in Python 2 when
        the ALLOW_UNICODE option is not used. The same test should pass
        in Python 3.
        """
        testdir.maketxtfile(
            test_doc="""
            >>> b'12'.decode('ascii')
            '12'
        """
        )
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        passed = int(sys.version_info[0] >= 3)
        reprec.assertoutcome(passed=passed, failed=int(not passed))

    @pytest.mark.skip('bytes are not supported yet')
    def test_bytes_literal(self, testdir: pytest.Testdir) -> None:
        """Test that doctests which output bytes fail in Python 3 when
        the ALLOW_BYTES option is not used. The same test should pass
        in Python 2 (#1287).
        """
        testdir.maketxtfile(
            test_doc="""
            >>> b'foo'
            'foo'
        """
        )
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        passed = int(sys.version_info[0] == 2)
        reprec.assertoutcome(passed=passed, failed=int(not passed))


class TestXDoctestSkips:
    """
    If all examples in a xdoctest are skipped due to the SKIP option, then
    the tests should be SKIPPED rather than PASSED. (#957)

    CommandLine
        pytest tests/test_plugin.py::TestXDoctestSkips
    """

    def test_xdoctest_skips_diabled(self, testdir: pytest.Testdir) -> None:
        testdir.makepyfile(
            foo="""
            import sys

            def foo():
                '''
                DisableDoctest:
                    >>> True
                    True
                '''
        """
        )
        result = testdir.runpytest('--xdoctest-modules', *EXTRA_ARGS)

        if True:
            pass
        else:
            result.stdout.fnmatch_lines(['*no tests ran*'])

    @pytest.fixture(params=['text', 'module'])
    def makedoctest(self, testdir, request):
        def makeit(xdoctest) -> None:
            mode = request.param
            if mode == 'text':
                testdir.maketxtfile(xdoctest)
            else:
                assert mode == 'module'
                testdir.makepyfile('"""\n%s"""' % xdoctest)

        return makeit

    def test_one_skipped_passed(self, testdir, makedoctest) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestSkips::test_one_skipped_passed
        """
        makedoctest("""
            >>> 1 + 1  # xdoctest: +SKIP
            4
            >>> 2 + 2
            4
        """)
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=1)

    def test_one_skipped_failed(self, testdir, makedoctest) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestSkips::test_one_skipped_failed
        """
        makedoctest("""
            >>> 1 + 1  # xdoctest: +SKIP
            4
            >>> 2 + 2
            200
        """)
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(failed=1)

    def test_all_skipped(self, testdir, makedoctest) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestSkips::test_all_skipped
        """
        makedoctest("""
            >>> 1 + 1  # xdoctest: +SKIP
            2
            >>> 2 + 2  # xdoctest: +SKIP
            200
        """)
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        # In xdoctest blocks are considered as a whole, so skipped lines do not
        # count towards completely skipped doctests unless nothing was run, as
        # is the case here.
        reprec.assertoutcome(passed=0, skipped=1)

    def test_all_skipped_global(
        self, testdir: pytest.Testdir, makedoctest
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctestSkips::test_all_skipped_global
        """
        # Test new global directive added in xdoctest
        makedoctest("""
            >>> # xdoctest: +SKIP
            >>> 1 + 1
            2
            >>> 2 + 2
            200
        """)
        reprec = testdir.inline_run(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=0, skipped=1)

    def test_vacuous_all_skipped(self, testdir, makedoctest) -> None:
        makedoctest('')
        reprec = testdir.inline_run('--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(passed=0, skipped=0)


class TestXDoctestModuleMetadata:
    def test_doctestplus_skip_metadata(self, testdir: pytest.Testdir) -> None:
        testdir.makepyfile(
            meta=utils.codeblock(
                """
                def _skip_targets():
                    return ['skip_me', 'SkipClass.*']

                __doctest_skip__ = _skip_targets()

                def skip_me():
                    '''
                    >>> 1
                    2
                    '''

                def keep_me():
                    '''
                    >>> 1
                    1
                    '''

                class SkipClass:
                    def method(self):
                        '''
                        >>> 1
                        2
                        '''
                """
            )
        )
        reprec = testdir.inline_run('--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(passed=1, skipped=2)


    def test_metadata_skip_reason_is_reported(
        self, testdir: pytest.Testdir
    ) -> None:
        testdir.makepyfile(
            meta=utils.codeblock(
                """
                __doctest_skip__ = ['skip_me']
                __doctest_requires__ = {
                    'needs_missing': ['definitely_missing_package_123456'],
                }

                def skip_me():
                    '''
                    >>> 1
                    2
                    '''

                def needs_missing():
                    '''
                    >>> 1
                    1
                    '''
                """
            )
        )
        result = testdir.runpytest(
            '--xdoctest-modules', '-rs', *EXTRA_ARGS
        )
        result.stdout.fnmatch_lines(['*listed in `__doctest_skip__`*'])
        result.stdout.fnmatch_lines(
            ['*unmet `__doctest_requires__` requirement*']
        )

    def test_doctestplus_requires_metadata(
        self, testdir: pytest.Testdir
    ) -> None:
        testdir.makepyfile(
            meta=utils.codeblock(
                """
                __doctest_requires__ = {
                    'needs_*': ['sys'],
                    'needs_version': ['pytest>=1'],
                    'needs_missing': ['definitely_missing_package_123456'],
                    'needs_unsatisfied': ['pytest>999999'],
                }

                def needs_sys():
                    '''
                    >>> 1
                    1
                    '''

                def needs_version():
                    '''
                    >>> 1
                    1
                    '''

                def needs_missing():
                    '''
                    >>> 1
                    1
                    '''

                def needs_unsatisfied():
                    '''
                    >>> 1
                    1
                    '''

                def keep_me():
                    '''
                    >>> 1
                    1
                    '''
                """
            )
        )
        reprec = testdir.inline_run('--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(passed=3, skipped=2)


class TestXDoctestAutoUseFixtures:
    SCOPES = ['module', 'session', 'class', 'function']

    def test_doctest_module_session_fixture(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        Test that session fixtures are initialized for xdoctest modules (#768)

        pytest tests/test_plugin.py -k test_doctest_module_session_fixture
        """
        # session fixture which changes some global data, which will
        # be accessed by doctests in a module
        testdir.makeconftest(
            """
            import pytest
            import sys

            @pytest.fixture(autouse=True, scope='session')
            def myfixture():
                assert not hasattr(sys, 'pytest_session_data')
                sys.pytest_session_data = 1
                yield
                del sys.pytest_session_data
        """
        )
        testdir.makepyfile(
            foo="""
            import sys

            def foo():
              '''
              >>> assert sys.pytest_session_data == 1
              '''

            def bar():
              '''
              >>> assert sys.pytest_session_data == 1
              '''
        """
        )
        result = testdir.runpytest('--xdoctest-modules', '-s')
        result.stdout.fnmatch_lines(['*2 passed*'])

    @pytest.mark.parametrize('scope', SCOPES)
    @pytest.mark.parametrize('enable_doctest', [True, False])
    def test_fixture_scopes(self, testdir, scope, enable_doctest) -> None:
        """Test that auto-use fixtures work properly with xdoctest modules.
        See #1057 and #1100.

        pytest tests/test_plugin.py -k test_fixture_scopes
        """
        testdir.makeconftest(
            """
            import pytest

            @pytest.fixture(autouse=True, scope="{scope}")
            def auto(request):
                return 99
        """.format(scope=scope)
        )
        testdir.makepyfile(
            test_1='''
            def test_foo():
                """
                >>> getfixture('auto') + 1
                100
                """
            def test_bar():
                assert 1
        '''
        )
        params = ('--xdoctest-modules',) if enable_doctest else ()
        passes = 3 if enable_doctest else 2
        result = testdir.runpytest(*params)

        result.stdout.fnmatch_lines(['* %d passed*' % passes])

    @pytest.mark.parametrize('scope', SCOPES)
    @pytest.mark.parametrize('autouse', [True, False])
    @pytest.mark.parametrize('use_fixture_in_doctest', [True, False])
    def test_fixture_module_doctest_scopes(
        self, testdir, scope, autouse, use_fixture_in_doctest
    ) -> None:
        """Test that auto-use fixtures work properly with xdoctest files.
        See #1057 and #1100.

        pytest tests/test_plugin.py -k test_fixture_module_doctest_scopes
        """
        testdir.makeconftest(
            """
            import pytest

            @pytest.fixture(autouse={autouse}, scope="{scope}")
            def auto(request):
                return 99
        """.format(scope=scope, autouse=autouse)
        )
        if use_fixture_in_doctest:
            testdir.maketxtfile(
                test_doc="""
                >>> getfixture('auto')
                99
            """
            )
        else:
            testdir.maketxtfile(
                test_doc="""
                >>> 1 + 1
                2
            """
            )
        result = testdir.runpytest(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        assert 'FAILURES' not in str(result.stdout.str())
        result.stdout.fnmatch_lines(['* 1 passed*'])

    @pytest.mark.parametrize('scope', SCOPES)
    def test_auto_use_request_attributes(
        self, testdir: pytest.Testdir, scope: str
    ) -> None:
        """Check that all attributes of a request in an autouse fixture
        behave as expected when requested for a xdoctest item.
        """
        testdir.makeconftest(
            """
            import pytest

            @pytest.fixture(autouse=True, scope="{scope}")
            def auto(request):
                if "{scope}" == 'module':
                    assert request.module is None
                if "{scope}" == 'class':
                    assert request.cls is None
                if "{scope}" == 'function':
                    assert request.function is None
                return 99
        """.format(scope=scope)
        )
        testdir.maketxtfile(
            test_doc="""
            >>> 1 + 1
            2
        """
        )
        result = testdir.runpytest(
            '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        assert 'FAILURES' not in str(result.stdout.str())
        result.stdout.fnmatch_lines(['* 1 passed*'])


@pytest.mark.skip
class TestXDoctestNamespaceFixture:
    """
    Not sure why these tests wont work

    FIXME: These dont work because xdoctest does not support running with
    fixtures yet.

    pytest tests/test_plugin.py::TestXDoctestNamespaceFixture
    """

    SCOPES = ['module', 'session', 'class', 'function']

    @pytest.mark.parametrize('scope', SCOPES)
    def test_namespace_doctestfile(
        self, testdir: pytest.Testdir, scope: str
    ) -> None:
        """
        Check that inserting something into the namespace works in a
        simple text file xdoctest
        """
        testdir.makeconftest(
            """
            import pytest
            import contextlib

            @pytest.fixture(autouse=True, scope="{scope}")
            def add_contextlib(doctest_namespace):
                doctest_namespace['cl'] = contextlib
        """.format(scope=scope)
        )
        p = testdir.maketxtfile("""
            >>> print(cl.__name__)
            contextlib
        """)
        reprec = testdir.inline_run(
            p, '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(passed=1)

    @pytest.mark.parametrize('scope', SCOPES)
    def test_namespace_pyfile(
        self, testdir: pytest.Testdir, scope: str
    ) -> None:
        """
        Check that inserting something into the namespace works in a
        simple Python file docstring xdoctest

        pytest tests/test_plugin.py::TestXDoctestNamespaceFixture::test_namespace_pyfile
        """
        testdir.makeconftest(
            """
            import pytest
            import contextlib

            @pytest.fixture(autouse=True, scope="{scope}")
            def add_contextlib(doctest_namespace):
                doctest_namespace['cl'] = contextlib
        """.format(scope=scope)
        )
        p = testdir.makepyfile("""
            def foo():
                '''
                >>> print(cl.__name__)
                contextlib
                '''
        """)
        reprec = testdir.inline_run(p, '--xdoctest-modules', *EXTRA_ARGS)
        reprec.assertoutcome(passed=1)


class TestXDoctestReportingOption:
    def _run_doctest_report(self, testdir: pytest.Testdir, format: str):
        testdir.makepyfile("""
            def foo():
                '''
                >>> # xdoc: -NORMALIZE_WHITESPACE
                >>> foo()
                   a  b
                0  1  4
                1  2  4
                2  3  6
                '''
                print('   a  b\\n'
                      '0  1  4\\n'
                      '1  2  5\\n'
                      '2  3  6')
            """)
        return testdir.runpytest(
            '--xdoctest-modules', '--xdoctest-report', format, *EXTRA_ARGS
        )

    @pytest.mark.parametrize('format', ['udiff', 'UDIFF', 'uDiFf'])
    def test_doctest_report_udiff(
        self, testdir: pytest.Testdir, format: str
    ) -> None:
        """
        pytest tests/test_plugin.py::TestXDoctestReportingOption::test_doctest_report_udiff
        """
        result = self._run_doctest_report(testdir, format)
        result.stdout.fnmatch_lines(
            [
                '     0  1  4',
                '    -1  2  4',
                '    +1  2  5',
                '     2  3  6',
            ]
        )

    def test_doctest_report_cdiff(self, testdir: pytest.Testdir) -> None:
        """
        pytest tests/test_plugin.py::TestXDoctestReportingOption::test_doctest_report_cdiff
        """
        result = self._run_doctest_report(testdir, 'cdiff')
        result.stdout.fnmatch_lines(
            [
                '         a  b',
                '      0  1  4',
                '    ! 1  2  4',
                '      2  3  6',
                '    --- 1,4 ----',
                '         a  b',
                '      0  1  4',
                '    ! 1  2  5',
                '      2  3  6',
            ]
        )

    def test_doctest_report_ndiff(self, testdir: pytest.Testdir) -> None:
        """
        pytest tests/test_plugin.py::TestXDoctestReportingOption::test_doctest_report_ndiff
        """
        result = self._run_doctest_report(testdir, 'ndiff')
        result.stdout.fnmatch_lines(
            [
                '         a  b',
                '      0  1  4',
                '    - 1  2  4',
                '    ?       ^',
                '    + 1  2  5',
                '    ?       ^',
                '      2  3  6',
            ]
        )

    @pytest.mark.parametrize('format', ['none', 'only_first_failure'])
    def test_doctst_report_neone_or_only_first_failure(
        self, testdir: pytest.Testdir, format: str
    ) -> None:
        """
        pytest tests/test_plugin.py::TestXDoctestReportingOption::test_doctest_report_none_or_only_first_failure
        """
        result = self._run_doctest_report(testdir, format)
        result.stdout.fnmatch_lines(
            [
                'Expected:',
                '       a  b',
                '    0  1  4',
                '    1  2  4',
                '    2  3  6',
                'Got:',
                '       a  b',
                '    0  1  4',
                '    1  2  5',
                '    2  3  6',
            ]
        )

    def test_doctest_report_invalid(self, testdir: pytest.Testdir) -> None:
        """
        pytest tests/test_plugin.py::TestXDoctestReportingOption::test_doctest_report_invalid
        """
        result = self._run_doctest_report(testdir, 'obviously_invalid_format')
        result.stderr.fnmatch_lines(
            [
                "*error: argument --xdoctest-report/--xdoc-report: invalid choice: 'obviously_invalid_format' (choose from*"
            ]
        )


class Disabled:
    def test_docstring_context_around_error(
        self, testdir: pytest.Testdir
    ) -> None:
        """Test that we show some context before the actual line of a failing
        xdoctest.

        # XDOCTEST DOES NOT SHOW NON-SOURCE CONTEXT

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_docstring_context_around_error
        """
        testdir.makepyfile('''
            def foo():
                """
                text-line-1
                text-line-2
                text-line-3
                text-line-4
                text-line-5
                text-line-6
                text-line-7
                text-line-8
                text-line-9
                text-line-10
                text-line-11
                >>> 1 + 1
                3

                text-line-after
                """
        ''')
        result = testdir.runpytest('--xdoctest-modules', *EXTRA_ARGS)
        result.stdout.fnmatch_lines(
            [
                '*docstring_context_around_error*',
                '005*text-line-3',
                '006*text-line-4',
                '013*text-line-11',
                '014*>>> 1 + 1',
                'Expected:',
                '    3',
                'Got:',
                '    2',
            ]
        )
        # lines below should be trimmed out
        assert 'text-line-2' not in result.stdout.str()
        assert 'text-line-after' not in result.stdout.str()

    def test_doctest_linedata_missing(self, testdir: pytest.Testdir) -> None:
        """
        REPLACES: test_doctest_linedata_missing
        REASON: Static parsing means we do know this line number.

        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctest_linedata_missing
        """
        testdir.tmpdir.join(Path('hello.py')).write(
            _pytest._code.Source("""
            class Fun:
                @property
                def test(self):
                    '''
                    >>> a = 1
                    >>> 1/0
                    '''
            """)
        )
        result = testdir.runpytest('--xdoctest-modules', *EXTRA_ARGS)
        result.stdout.fnmatch_lines(
            [
                '*hello*',
                '*EXAMPLE LOCATION UNKNOWN, not showing all tests of that example*',
                '*1/0*',
                '*REASON*ZeroDivision*',
                '*1 failed*',
            ]
        )

    def test_doctestmodule_with_fixtures(self, testdir: pytest.Testdir) -> None:
        p = testdir.makepyfile("""
            '''
                >>> dir = getfixture('tmpdir')
                >>> type(dir).__name__
                'LocalPath'
            '''
        """)
        reprec = testdir.inline_run(p, '--xdoctest-modules')
        reprec.assertoutcome(passed=1)

    def test_doctestmodule_three_tests(self, testdir: pytest.Testdir) -> None:
        p = testdir.makepyfile("""
            '''
            >>> dir = getfixture('tmpdir')
            >>> type(dir).__name__
            'LocalPath'
            '''
            def my_func():
                '''
                >>> magic = 42
                >>> magic - 42
                0
                '''
            def not_useful():
                pass
            def another():
                '''
                >>> import os
                >>> os is os
                True
                '''
        """)
        reprec = testdir.inline_run(p, '--xdoctest-modules')
        reprec.assertoutcome(passed=3)

    def test_doctestmodule_two_tests_one_fail(
        self, testdir: pytest.Testdir
    ) -> None:
        """
        CommandLine:
            pytest tests/test_plugin.py::TestXDoctest::test_doctestmodule_two_tests_one_fail
        """
        p = testdir.makepyfile("""
            class MyClass:
                def bad_meth(self):
                    '''
                    >>> magic = 42
                    >>> magic
                    0
                    '''
                def nice_meth(self):
                    '''
                    >>> magic = 42
                    >>> magic - 42
                    0
                    '''
        """)
        reprec = testdir.inline_run(p, '--xdoctest-modules')
        reprec.assertoutcome(failed=1, passed=1)

    def test_non_ignored_whitespace(self, testdir: pytest.Testdir) -> None:
        testdir.makeini("""
            [pytest]
            doctest_optionflags = ELLIPSIS
        """)
        p = testdir.makepyfile("""
            class MyClass:
                '''
                >>> a = "foo    "
                >>> print(a)
                foo
                '''
                pass
        """)
        reprec = testdir.inline_run(p, '--xdoctest-modules')
        reprec.assertoutcome(failed=1, passed=0)

    def test_non_ignored_whitespace_glob(self, testdir: pytest.Testdir) -> None:
        testdir.makeini("""
            [pytest]
            doctest_optionflags = ELLIPSIS
        """)
        p = testdir.maketxtfile(
            xdoc="""
            >>> a = "foo    "
            >>> print(a)
            foo
        """
        )
        reprec = testdir.inline_run(
            p, '--xdoctest-glob=x*.txt', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        reprec.assertoutcome(failed=1, passed=0)

    def test_ignore_import_errors_on_doctest(
        self, testdir: pytest.Testdir
    ) -> None:
        p = testdir.makepyfile("""
            import asdf

            def add_one(x):
                '''
                >>> add_one(1)
                2
                '''
                return x + 1
        """)

        reprec = testdir.inline_run(
            p, '--xdoctest-modules', '--xdoctest-ignore-import-errors'
        )
        reprec.assertoutcome(skipped=1, failed=1, passed=0)

    def test_unicode_doctest(self, testdir: pytest.Testdir) -> None:
        """
        Test case for issue 2434: DecodeError on Python 2 when xdoctest contains non-ascii
        characters.
        """
        p = testdir.maketxtfile(
            test_unicode_doctest="""
            .. xdoctest::

                >>> print(
                ...    "Hi\\n\\nByé")
                Hi
                ...
                Byé
                >>> 1/0  # Byé
                1
        """
        )
        result = testdir.runpytest(
            p, '--xdoctest-modules', *(EXTRA_ARGS + OLD_TEXT_ARGS)
        )
        result.stdout.fnmatch_lines(
            [
                '* REASON: ZeroDivisionError*',
                '*1 failed*',
            ]
        )

    def test_reportinfo(self, testdir: pytest.Testdir) -> None:
        """
        Test case to make sure that XDoctestItem.reportinfo() returns lineno.
        """
        p = testdir.makepyfile(
            test_reportinfo="""
            def foo(x):
                '''
                    >>> foo('a')
                    'b'
                '''
                return 'c'
        """
        )
        items, reprec = testdir.inline_genitems(p, '--xdoctest-modules')
        reportinfo = items[0].reportinfo()
        assert reportinfo[1] == 1


class TestPytestEmbedding:
    @pytest.fixture(autouse=True)
    def _disable_plugin_autoload(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv('PYTEST_DISABLE_PLUGIN_AUTOLOAD', '1')

    def test_namespace_fixture_with_normal_plugin(
        self, testdir: pytest.Testdir
    ) -> None:
        testdir.makeconftest(
            """
            import pytest

            @pytest.fixture
            def xdoctest_namespace():
                return {'embedded_value': 42}
            """
        )
        testdir.makepyfile(
            sample="""
            def check_namespace():
                '''
                >>> embedded_value
                42
                '''
            """
        )
        result = testdir.inline_run(
            '--xdoctest-modules', '-p', 'xdoctest.plugin', *EXTRA_ARGS
        )
        result.assertoutcome(passed=1)

    def test_namespace_fixture_dependency_error_is_not_hidden(
        self, testdir: pytest.Testdir
    ) -> None:
        testdir.makeconftest(
            """
            import pytest

            @pytest.fixture
            def xdoctest_namespace(missing_namespace_dependency):
                return {}
            """
        )
        testdir.makepyfile(
            sample="""
            def check_namespace():
                '''
                >>> 1 + 1
                2
                '''
            """
        )
        result = testdir.runpytest(
            '--xdoctest-modules',
            '-q',
            '-p',
            'xdoctest.plugin',
            *EXTRA_ARGS,
        )
        result.assert_outcomes(errors=1)
        result.stdout.fnmatch_lines(
            ["*fixture 'missing_namespace_dependency' not found*"]
        )

    def test_embedded_item_without_namespace_fixture(
        self, testdir: pytest.Testdir, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        testdir.makeconftest(
            """
            from pathlib import Path

            import pytest

            from xdoctest.doctest_example import DocTest
            from xdoctest.plugin import XDoctestItem


            class EmbeddedFile(pytest.File):
                def collect(self):
                    node_path = getattr(self, 'path', None)
                    if node_path is None:
                        node_path = self.fspath
                    dtest = DocTest(
                        docsrc='>>> 1 + 1\\n2',
                        callname='embedded',
                        lineno=1,
                        fpath=str(node_path),
                        mode='pytest',
                    )
                    yield XDoctestItem.from_parent(
                        self, name='embedded', dtest=dtest
                    )


            if pytest.__version__ < '7.':
                def pytest_collect_file(path, parent):
                    if path.ext == '.embed':
                        return EmbeddedFile.from_parent(parent, fspath=path)
            else:
                def pytest_collect_file(file_path, parent):
                    if file_path.suffix == '.embed':
                        return EmbeddedFile.from_parent(
                            parent, path=Path(file_path)
                        )
            """
        )
        testdir.makefile('.embed', embedded='placeholder')
        source_root = Path(__file__).resolve().parents[1] / 'src'
        monkeypatch.setenv('PYTHONPATH', str(source_root))
        result = testdir.runpytest_subprocess('-q')
        result.assert_outcomes(passed=1)

    def test_installed_doctestplus_owns_rst_textfile(
        self, testdir: pytest.Testdir, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pytest.importorskip('pytest_doctestplus')
        path = testdir.makefile(
            '.rst',
            narrative="""
            .. doctest-skip::

                >>> raise RuntimeError('doctestplus should skip this')
            """,
        )
        source_root = Path(__file__).resolve().parents[1] / 'src'
        monkeypatch.setenv('PYTHONPATH', str(source_root))
        result = testdir.runpytest_subprocess(
            path,
            '-p',
            'xdoctest.plugin',
            '-p',
            'pytest_doctestplus.plugin',
            '--doctest-plus',
            '--doctest-glob=*.rst',
            '--xdoctest-glob=*.rst',
            '-q',
            '-rs',
        )
        result.assert_outcomes(skipped=1)

    def test_doctestplus_textfile_ownership_detection(
        self, testdir: pytest.Testdir
    ) -> None:
        from types import SimpleNamespace
        from typing import Any, List, Set

        from xdoctest.plugin import _doctestplus_owns_textfile

        class FakePluginManager:
            def __init__(self, plugin_names: Set[str]) -> None:
                self.plugin_names = plugin_names

            def hasplugin(self, name: str) -> bool:
                return name in self.plugin_names

        def make_config(
            plugin_names: Set[str], doctest_globs: List[str]
        ) -> Any:
            return SimpleNamespace(
                pluginmanager=FakePluginManager(plugin_names),
                option=SimpleNamespace(doctestglob=doctest_globs),
            )

        if pytest.__version__ < '7.':
            path = testdir.tmpdir.join(Path('narrative.txt'))
        else:
            path = Path('narrative.txt')
        loader_only = make_config({'pytest_doctestplus'}, ['*.txt'])
        active_match = make_config({'doctestplus'}, ['*.txt'])
        active_mismatch = make_config({'doctestplus'}, ['*.rst'])

        assert not _doctestplus_owns_textfile(loader_only, path)
        assert _doctestplus_owns_textfile(active_match, path)
        assert not _doctestplus_owns_textfile(active_mismatch, path)
