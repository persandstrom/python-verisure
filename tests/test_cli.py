"""Tests for the verisure CLI option parsing.

Three option patterns are generated from Session query methods:
  - Flag: no arguments (e.g. --arm-state)
  - Required+optional args via QueryOption (e.g. --arm-away CODE [FORCE_ARM])
  - No options passed at all
"""

import inspect
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from verisure import (
    AuthenticationError,
    RateLimitError,
    RequestError,
    ResponseError,
    Session,
)
from verisure.__main__ import cli


def invoke(*args):
    runner = CliRunner()
    return runner.invoke(cli, ['user@example.com', 'password'] + list(args))


def test_help_shows_all_option_patterns():
    """--help should render all four option patterns correctly.

    Patterns:
      - Flag (no metavar):                --arm-state
      - Single required arg:              --disarm CODE
      - Multiple required args (tuple):   --door-lock <DEVICELABEL CODE>...
      - Required+optional (QueryOption):  --arm-away CODE [FORCE_ARM=False]
      - Optional-only (QueryOption):      --cameras-image-series [LIMIT=50] [OFFSET=0]
    """
    runner = CliRunner(env={'COLUMNS': '120'})
    result = runner.invoke(cli, ['--help'])
    assert result.exit_code == 0
    assert '--arm-state ' in result.output                                  # flag: no metavar
    assert '--disarm CODE' in result.output                                 # single required arg
    assert '--door-lock <DEVICELABEL CODE>' in result.output                # tuple of required args
    assert '--arm-away CODE [FORCE_ARM=False]' in result.output             # required + optional
    assert '--cameras-image-series [LIMIT=50] [OFFSET=0]' in result.output  # optional only


@patch('verisure.__main__.Session')
def test_no_options_outputs_empty_result(MockSession):
    """Pattern: no query options — should succeed and print an empty result."""
    session = MagicMock()
    session.login_cookie.return_value = {
        'data': {'account': {'installations': [{'giid': 'abc'}]}}}
    session.request.return_value = []
    MockSession.return_value = session

    result = invoke()
    assert result.exit_code == 0
    assert result.output.strip() == '[]'


@patch('verisure.__main__.Session')
def test_required_and_optional_args_pattern_with_required_arg(MockSession):
    """Pattern: QueryOption with required+optional args — required arg provided should succeed."""
    session = MagicMock()
    session.login_cookie.return_value = {
        'data': {'account': {'installations': [{'giid': 'abc'}]}}}

    session.request.return_value = []
    MockSession.return_value = session

    result = invoke('--arm-away', '1234')
    assert result.exit_code == 0


def test_required_and_optional_args_pattern_missing_required_arg():
    """Pattern: QueryOption with required+optional args — missing required arg should fail."""
    runner = CliRunner()
    result = runner.invoke(cli, ['user@example.com', 'password', '--arm-away'])
    assert result.exit_code != 0
    assert '--arm-away' in result.output


@patch('verisure.__main__.Session')
def test_flag_pattern(MockSession):
    """Pattern: flag option with no arguments — should succeed without any argument."""
    session = MagicMock()
    session.login_cookie.return_value = {
        'data': {'account': {'installations': [{'giid': 'abc'}]}}}
    session.request.return_value = []
    MockSession.return_value = session

    result = invoke('--arm-state')
    assert result.exit_code == 0


def make_session():
    session = MagicMock()
    session.login_cookie.return_value = {
        'data': {'account': {'installations': [{'giid': 'abc'}]}}}
    session.request.return_value = []
    return session


@pytest.mark.parametrize('options, method, expected', [
    (['--arm-away', '1234'], 'arm_away', {'code': '1234'}),
    (['--arm-away', '1234', 'true'], 'arm_away',
     {'code': '1234', 'force_arm': True}),
    (['--arm-home', '1234'], 'arm_home', {'code': '1234'}),
    (['--cameras-image-series'], 'cameras_image_series', {}),
    (['--cameras-image-series', '10'], 'cameras_image_series', {'limit': 10}),
    (['--cameras-image-series', '10', '5'], 'cameras_image_series',
     {'limit': 10, 'offset': 5}),
])
@pytest.mark.parametrize('options_first', [True, False])
@patch('verisure.__main__.Session')
def test_optional_args_before_and_after_username(
        MockSession, options_first, options, method, expected):
    """Optional values must not swallow USERNAME."""
    session = make_session()
    operation = MagicMock()
    operation.__signature__ = inspect.signature(getattr(Session, method))
    setattr(session, method, operation)
    MockSession.return_value = session
    user = ['user@example.com', 'password']

    result = CliRunner().invoke(
        cli, options + user if options_first else user + options)

    assert result.exit_code == 0, result.output
    assert MockSession.call_args.args[:2] == tuple(user)
    operation.assert_called_once_with(**expected)


@pytest.mark.parametrize('error', [
    AuthenticationError('bad credentials'),
    RateLimitError('too many requests'),
    RequestError('no network'),
    ResponseError(500, 'server error'),
])
@pytest.mark.parametrize('method', ['login', 'login_cookie', 'request'])
@patch('verisure.__main__.Session')
def test_errors_are_printed_without_traceback(MockSession, method, error):
    session = make_session()
    if method == 'login' or isinstance(error, AuthenticationError):
        session.login_cookie.side_effect = AuthenticationError('expired')
        session.login.return_value = {
            'data': {'account': {'installations': [{'giid': 'abc'}]}}}
    if not (method == 'login_cookie'
            and isinstance(error, AuthenticationError)):
        getattr(session, method).side_effect = error
    else:
        session.login.side_effect = error
    MockSession.return_value = session

    result = invoke('--arm-state')

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert f'Error: {type(error).__name__}: {error}' in result.output
