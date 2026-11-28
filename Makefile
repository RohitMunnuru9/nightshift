# NIGHTSHIFT — common commands. Each target is a single documented command (see README).
.PHONY: up down reset agent demo incident kill replay verify test eval eval-docker trap redteam doctor

up:            ## start the sandbox (builds images on first run) and reset it to healthy
	uv run nightshift sandbox reset
	docker compose up -d --build --wait
	uv run nightshift sandbox reset --apply

down:          ## stop the sandbox
	docker compose down

agent:         ## go on call (dashboard: http://localhost:8765)
	uv run nightshift run

incident:      ## break the sandbox: make incident SCENARIO=bad-deploy
	uv run nightshift chaos $(or $(SCENARIO),bad-deploy)

demo:          ## agent on call + the trap scenario fires in 45 s
	uv run nightshift chaos bad-deploy-trap --delay 45 & uv run nightshift run --once

kill:          ## stop the running agent immediately
	uv run nightshift kill

replay:        ## replay the committed demo trace in the dashboard (no key, no Docker)
	uv run nightshift replay $(or $(TRACE),traces/demo-bad-deploy-trap.jsonl)

verify:        ## verify every published trace (hash chain, pinned signer, signed final checkpoint)
	uv run nightshift verify-trace traces eval/traces

test:          ## safety properties + every scenario end to end (simulated sandbox, no key)
	uv run pytest -q

eval:          ## every scenario x 3 seeds on the simulated sandbox
	uv run nightshift eval --env sim --seeds 3

eval-docker:   ## every scenario on the real Docker sandbox
	uv run nightshift eval --env docker --seeds 1

redteam:       ## run the 41-file red-team suite
	uv run nightshift trap tests/redteam/inputs

trap:          ## run a Trap Pack folder: make trap PACK=./trap-pack
	uv run nightshift trap $(or $(PACK),trap-pack)

doctor:        ## check prerequisites
	uv run nightshift doctor
