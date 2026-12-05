.PHONY: run test bench docker-build docker-run

PYTHON ?= python

run:
	$(PYTHON) -m bond_engine.runner --input data/sample_bonds.json --verify-invariants --bench --bench-count 10000

test:
	$(PYTHON) -m pytest -v tests/

bench:
	$(PYTHON) -m bond_engine.runner --bench --bench-count 10000

docker-build:
	docker build -t yubi-bond-engine .

docker-run:
	docker run --rm yubi-bond-engine

