#!/usr/bin/env bash
# exit on error
set -o errexit

# Install python dependencies
pip install -r requirements.txt

# Install Playwright Chromium browser and its system dependencies
playwright install chromium
playwright install-deps chromium
