""" Setup for python-verisure """

from pathlib import Path

from setuptools import setup

README = Path(__file__).with_name('README.md').read_text(encoding='utf-8')

setup(
    name='vsure',
    version='2.10.4',
    description='Read and change status of verisure devices through '
    + 'verisure app API.',
    long_description=README,
    long_description_content_type='text/markdown',
    url='https://github.com/persandstrom/python-verisure',
    author='Per Sandstrom',
    author_email='per.j.sandstrom@gmail.com',
    license='MIT',
    classifiers=[
        'Development Status :: 4 - Beta',
        'Intended Audience :: Developers',
        'Topic :: Home Automation',
        'License :: OSI Approved :: MIT License',
        'Programming Language :: Python :: 3.10',
        'Programming Language :: Python :: 3.11',
        'Programming Language :: Python :: 3.12',
    ],
    keywords='home automation verisure',
    setup_requires=['wheel'],
    python_requires='>=3.10',
    install_requires=[
        'requests>=2.33.0',
        'click>=8.0'],
    packages=['verisure'],
    zip_safe=True,
    entry_points='''
        [console_scripts]
        vsure=verisure.__main__:cli
    '''
    )
