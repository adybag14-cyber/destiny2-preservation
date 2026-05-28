.PHONY: archive-manifest archive-manifest-en init-db

archive-manifest:
	python3 scripts/archive_manifest.py

archive-manifest-en:
	python3 scripts/archive_manifest.py --download-world --language en

init-db:
	docker compose up -d postgres minio

