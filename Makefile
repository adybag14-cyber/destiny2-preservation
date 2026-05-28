.PHONY: archive-manifest archive-manifest-en build-catalog export-catalog serve-catalog test init-db

archive-manifest:
	python3 scripts/archive_manifest.py

archive-manifest-en:
	python3 scripts/archive_manifest.py --download-world --language en

build-catalog:
	python3 scripts/build_catalog.py

export-catalog:
	python3 scripts/export_catalog.py --zip

serve-catalog:
	python3 scripts/serve_catalog.py

test:
	python3 -m unittest discover -s tests

init-db:
	docker compose up -d postgres minio
