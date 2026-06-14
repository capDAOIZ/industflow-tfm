PYTHON ?= python
DEMO_URI ?= mongodb://localhost:27017/mip_demo

.PHONY: bootstrap setup prepare start verify-fast verify-full semantic final-evidence delivery
bootstrap:
	powershell -ExecutionPolicy Bypass -File scripts/bootstrap.ps1

setup:
	powershell -ExecutionPolicy Bypass -File scripts/setup.ps1

prepare:
	MONGO_URI=$(DEMO_URI) mip --uri mongodb://localhost:27017/mip demo prepare --database mip_demo

semantic:
	MONGO_URI=$(DEMO_URI) mip semantic prepare

start:
	powershell -ExecutionPolicy Bypass -File scripts/start-demo.ps1

verify-fast:
	powershell -ExecutionPolicy Bypass -File scripts/verify-fast.ps1

verify-full:
	powershell -ExecutionPolicy Bypass -File scripts/verify-full.ps1

final-evidence:
	powershell -ExecutionPolicy Bypass -File scripts/capture-final-evidence.ps1

delivery:
	powershell -ExecutionPolicy Bypass -File scripts/prepare-delivery.ps1
