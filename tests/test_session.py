"""Tests for Session.download_image."""

from unittest.mock import MagicMock, patch

import pytest
import requests

from verisure.session import RequestError, Session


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
