#!/bin/bash

pkg install ffmpeg
python -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install yt_dlp
