.PHONY: run test bench docker-build docker-run

PYTHON ?= python

run:
	PYTHONPATH=src $(PYTHON) -m bond_engine.runner --input data/sample_bonds.json --verify-invariants --bench --bench-count 10000

test:
	PYTHONPATH=src $(PYTHON) -m pytest -v tests/

bench:
	PYTHONPATH=src $(PYTHON) -m bond_engine.runner --bench --bench-count 10000

docker-build:
	docker build -t yubi-bond-engine .

docker-run:
	docker run --rm yubi-bond-engine
