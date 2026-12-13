"""Run existing synthetic tests against the variant with owned temp writes."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value


def main():
    previous=sys.modules.get('reduce_profile')
    sys.modules['reduce_profile']=load('reduce_profile',HERE/'reduce_profile.py')
    original_temporary_directory=tempfile.TemporaryDirectory
    try:
        source=(ROOT/'e2/test_reduce_profile.py').read_text()
        context_line='code = Path(__file__).resolve().parents[1]'
        if source.count(context_line)!=1:raise ValueError('Parent fixture context changed')
        # Keep every assertion and fixture algorithm. Only separate the fixture's
        # source-code lookup from its owned temporary-file directory context.
        source=source.replace(context_line,'code = ORIGINAL_CODE_ROOT')
        tests=types.ModuleType('serial_proposal_parent_regressions')
        tests.__file__=str(HERE/'parent_contract_fixture_context.py')
        tests.ORIGINAL_CODE_ROOT=ROOT
        exec(compile(source,str(ROOT/'e2/test_reduce_profile.py'),'exec'),tests.__dict__)
        with original_temporary_directory(dir=HERE,prefix='parent-regressions-') as owned:
            def redirected(*args,**kwargs):
                kwargs['dir']=owned
                return original_temporary_directory(*args,**kwargs)
            with mock.patch.object(tempfile,'TemporaryDirectory',side_effect=redirected):
                result=unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromModule(tests))
        return 0 if result.wasSuccessful() else 1
    finally:
        if previous is None:sys.modules.pop('reduce_profile',None)
        else:sys.modules['reduce_profile']=previous


if __name__=='__main__':raise SystemExit(main())
