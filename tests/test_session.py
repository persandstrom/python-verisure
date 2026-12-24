"""Tests for Session image download, cookie file and MFA."""

import os
import pickle
import stat
from unittest.mock import MagicMock, patch

import pytest
import requests

from verisure.session import (
    LoginError,
    RateLimitError,
    RequestError,
    ResponseError,
    Session,
)


def make_session(tmp_path):
    session = Session('user@example.com', 'password',
                      cookie_file_name=str(tmp_path / 'cookie'))
    jar = requests.cookies.RequestsCookieJar()
    jar.set('vs-access', 'access-token', domain='automation01.verisure.com')
    jar.set('vid', 'vid-value', domain='automation01.verisure.com')
    session._cookies = jar
    return session


def ok_response(content=b'\xff\xd8\xff\xe0jpeg'):
    response = MagicMock()
    response.raise_for_status.return_value = None
    response.iter_content.return_value = [content]
    return response


@patch('verisure.session.requests.get')
def test_download_image_sends_cookies_to_verisure_host(mock_get, tmp_path):
    session = make_session(tmp_path)
    mock_get.return_value = ok_response()
    target = tmp_path / 'image.jpg'

    session.download_image(
        'https://m-api02.verisure.com/media/123.jpg', str(target))

    cookies = mock_get.call_args.kwargs['cookies']
    assert cookies == {'vs-access': 'access-token', 'vid': 'vid-value'}
    assert target.read_bytes() == b'\xff\xd8\xff\xe0jpeg'


@pytest.mark.parametrize('url', [
    'https://verisure-z1-prod.s3.amazonaws.com/image.jpeg?Signature=x',
    'https://verisure.com.evil.example/image.jpeg',
    'http://m-api02.verisure.com/image.jpeg',
])
@patch('verisure.session.requests.get')
def test_download_image_does_not_leak_cookies(mock_get, url, tmp_path):
    session = make_session(tmp_path)
    mock_get.return_value = ok_response()

    session.download_image(url, str(tmp_path / 'image.jpg'))

    assert mock_get.call_args.kwargs['cookies'] is None


@patch('verisure.session.requests.get')
def test_download_image_unauthorized_raises_and_writes_nothing(
        mock_get, tmp_path):
    session = make_session(tmp_path)
    response = MagicMock()
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        '401 Unauthorized')
    mock_get.return_value = response
    target = tmp_path / 'image.jpg'

    with pytest.raises(RequestError):
        session.download_image(
            'https://m-api02.verisure.com/media/123.jpg', str(target))

    assert not target.exists()


@patch('verisure.session.requests.get')
def test_download_image_interrupted_raises_and_keeps_existing_file(
        mock_get, tmp_path):
    def interrupted(chunk_size):
        yield b'partial'
        raise requests.exceptions.ChunkedEncodingError('Connection broken')

    session = make_session(tmp_path)
    response = ok_response()
    response.iter_content.side_effect = interrupted
    mock_get.return_value = response
    target = tmp_path / 'image.jpg'
    url = 'https://m-api02.verisure.com/media/123.jpg'

    with pytest.raises(RequestError):
        session.download_image(url, str(target))
    assert not target.exists()

    target.write_bytes(b'previous image')
    with pytest.raises(RequestError):
        session.download_image(url, str(target))
    assert target.read_bytes() == b'previous image'


@pytest.mark.skipif(os.name == 'nt', reason='POSIX permissions')
@pytest.mark.parametrize('already_exists', [True, False])
def test_cookie_file_only_accessible_by_owner(already_exists, tmp_path):
    session = make_session(tmp_path)
    cookie_file = tmp_path / 'cookie'
    if already_exists:
        cookie_file.write_bytes(b'old')
        cookie_file.chmod(0o644)

    session._save_cookie_file()

    assert stat.S_IMODE(cookie_file.stat().st_mode) == 0o600
    session._load_cookie_file_into_memory()
    assert session._cookies.get('vs-access') == 'access-token'


@patch('verisure.session.os.chmod', side_effect=PermissionError('not owner'))
def test_cookie_file_saved_when_chmod_fails(_mock_chmod, tmp_path):
    session = make_session(tmp_path)

    session._save_cookie_file()

    with open(tmp_path / 'cookie', 'rb') as cookie_file:
        assert pickle.load(cookie_file).get('vid') == 'vid-value'


def request_mfa(tmp_path, results):
    """Call request_mfa, results are outcomes of the requests by MFA type"""
    session = make_session(tmp_path)
    session._mfa_login_pending = True
    requested = []

    def post(url, **_kwargs):
        mfa_type = url.rpartition('=')[2]
        requested.append(mfa_type)
        if isinstance(results[mfa_type], Exception):
            raise results[mfa_type]
        return MagicMock(status_code=200)

    session._post = post
    try:
        session.request_mfa()
    except LoginError as ex:
        return requested, ex
    return requested, None


def test_request_mfa_only_uses_phone_when_accepted(tmp_path):
    assert request_mfa(tmp_path, {'phone': 'ok'}) == (['phone'], None)


@pytest.mark.parametrize('rejected', [
    LoginError('no phone number', 400),
    ResponseError(500, 'server error'),
])
def test_request_mfa_falls_back_to_email(rejected, tmp_path):
    assert request_mfa(tmp_path, {'phone': rejected, 'email': 'ok'}) == (
        ['phone', 'email'], None)


def test_request_mfa_raises_when_both_are_rejected(tmp_path):
    email_error = LoginError('no email', 400)

    requested, error = request_mfa(
        tmp_path, {'phone': LoginError('no phone', 400), 'email': email_error})

    assert requested == ['phone', 'email']
    assert error.__cause__ is email_error


@pytest.mark.parametrize('failure', [
    RateLimitError('too many requests'),
    RequestError('no network'),
])
def test_request_mfa_does_not_try_email_when_it_can_not_help(
        failure, tmp_path):
    requested, error = request_mfa(tmp_path, {'phone': failure})

    assert requested == ['phone']
    assert error.__cause__ is failure
