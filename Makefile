PY ?= python3
export PYTHONPATH := src

setup:
	$(PY) -m recalldesk.cli setup

demo:
	$(PY) -m recalldesk.cli demo

benchmark:
	$(PY) -m recalldesk.cli benchmark --passes $(PASSES)

report:
	$(PY) -m recalldesk.cli report

test:
	$(PY) -m pytest -q

assets:
	$(PY) scripts/make_video.py
	$(PY) scripts/make_deck.py

.PHONY: setup demo benchmark report test assets
