IMAGE_RUNTIME := bondengine:runtime
IMAGE_TEST := bondengine:test

.PHONY: build build-test run test local-run clean

build:
	docker build --target runtime -t $(IMAGE_RUNTIME) .

build-test:
	docker build --target test -t $(IMAGE_TEST) .

run: build
	docker run --rm $(IMAGE_RUNTIME)

test: build-test
	docker run --rm $(IMAGE_TEST)

local-run:
	PYTHONPATH=src python3 -m bondengine.cli --data-dir data/sample

clean:
	rm -rf __pycache__ .pytest_cache .hypothesis out
	find src tests -name "__pycache__" -type d -exec rm -rf {} +
