"""The AI assistant (Phase 4; ADR-0008, docs/phase-4/).

Every model call goes through SaaS-OS governed inference
(`saas_os.inference.run_inference`), from `assistant.gateway` only. Which
module may import which SaaS-OS interface is enforced by tests in
`tests/test_unit.py` (import-linter cannot name subpackages of an external
package).
"""
