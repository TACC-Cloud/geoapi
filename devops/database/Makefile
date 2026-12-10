IMAGE ?= taccwma/geoapi-postgis
TAG ?= 18-3.7-alpine

.PHONY: start
start:
	docker compose -f docker-compose-database.yml up -d

.PHONY: logs
logs:
	docker compose -f docker-compose-database.yml logs -f

.PHONY: stop
stop:
	docker compose -f docker-compose-database.yml down

.PHONY: build
build:
	docker build -t $(IMAGE):$(TAG) .

.PHONY: push
push:
	docker push $(IMAGE):$(TAG)

.PHONY: scan
scan:
	docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v $(HOME)/.cache:/root/.cache/ aquasec/trivy image $(IMAGE):$(TAG)
