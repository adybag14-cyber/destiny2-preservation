.PHONY: archive-manifest archive-manifest-en archive-pages archive-news build-catalog archive-index verify-archive-index export-catalog diff-catalog static-mirror verify-static-mirror integrity-create integrity-verify pack-archive policy-scan serve-catalog serve-cleanroom healthcheck test init-db

archive-manifest:
	python3 scripts/archive_manifest.py

archive-manifest-en:
	python3 scripts/archive_manifest.py --download-world --language en

archive-pages:
	python3 scripts/archive_pages.py

archive-news:
	python3 scripts/archive_bungie_news.py

build-catalog:
	python3 scripts/build_catalog.py

archive-index:
	python3 scripts/build_archive_index.py build

verify-archive-index:
	python3 scripts/build_archive_index.py verify

export-catalog:
	python3 scripts/export_catalog.py --zip

diff-catalog:
	python3 scripts/diff_catalog.py storage/catalog/catalog.sqlite storage/catalog/catalog.sqlite --summary-only

static-mirror:
	python3 scripts/build_static_mirror.py build

verify-static-mirror:
	python3 scripts/build_static_mirror.py verify "$$(python3 -c 'import json; print(json.load(open("storage/mirrors/latest.json"))["mirror_dir"])')"

integrity-create:
	python3 scripts/integrity.py create

integrity-verify:
	python3 scripts/integrity.py verify

pack-archive:
	python3 scripts/backup_archive.py pack

policy-scan:
	python3 scripts/policy_scan.py

serve-catalog:
	python3 scripts/serve_catalog.py

serve-cleanroom:
	python3 scripts/serve_cleanroom.py

healthcheck:
	python3 scripts/healthcheck.py

test:
	python3 -m unittest discover -s tests

init-db:
	docker compose up -d postgres minio
