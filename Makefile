.PHONY: test demo gate clean

PYTHON ?= python3

test:
	$(PYTHON) -m unittest discover -s tests -v

demo:
	$(PYTHON) -m promptlens run examples/support_suite.json --provider replay --fixture examples/good_responses.json --report reports/baseline.html --json-out reports/baseline.json
	$(PYTHON) -m promptlens run examples/support_suite.json --provider replay --fixture examples/regressed_responses.json --baseline reports/baseline.json --report reports/regression.html --json-out reports/regression.json

gate: demo
	$(PYTHON) -m promptlens run examples/support_suite.json --provider replay --fixture examples/regressed_responses.json --baseline reports/baseline.json --fail-under 0.9

clean:
	rm -rf reports/*.html reports/*.json
