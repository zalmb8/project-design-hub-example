# Use this checkout's .venv when it exists (the Orca setup script creates one per worktree).
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

.PHONY: validate index test check new

validate:
	$(PYTHON) scripts/validate.py

index:
	$(PYTHON) scripts/build_index.py

test:
	$(PYTHON) tests/test_schema.py
	$(PYTHON) tests/test_templates.py
	$(PYTHON) tests/test_validate.py
	$(PYTHON) tests/test_new_entity.py

check:
	$(PYTHON) scripts/gen_schema.py --check
	$(PYTHON) scripts/validate.py
	$(PYTHON) scripts/build_index.py --check
	$(MAKE) test

# TYPE, TITLE, OWNER, PARENT, TARGET and IMPLEMENTS reach the recipe as environment variables, so the
# shell expands them ($$TITLE) and titles with quotes or backslashes pass through intact.
new:
	@if [ -z "$$TYPE" ] || [ -z "$$TITLE" ]; then \
		echo 'Usage: make new TYPE=cmp TITLE="Billing Service" [OWNER=@handle] [PARENT=SYS-001] [TARGET=CMP-001] [IMPLEMENTS=CMP-004,CTR-002]'; \
		exit 1; \
	fi
	$(PYTHON) scripts/new_entity.py --type "$$TYPE" --title "$$TITLE" \
		$${OWNER:+--owner "$$OWNER"} \
		$${PARENT:+--parent "$$PARENT"} \
		$${TARGET:+--target "$$TARGET"} \
		$${IMPLEMENTS:+--implements "$$IMPLEMENTS"}
