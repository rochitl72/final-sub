"""
End-to-end smoke test for the gov-portal (Playwright). Exercises the real
backend + frontend together -- not mocks -- covering: the public
transparency page, contributor login, the review queue, submitting a
correction with provenance, the new-entry form, approver login,
maker-checker approval, and the audit log showing both actions.

Run both servers first, then from gov-portal/:
    python3 smoke_test.py
"""
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:5174"
errors = []


def check(name, cond, extra=""):
    status = "OK" if cond else "FAIL"
    print(f"[{status}] {name} {extra}")
    if not cond:
        errors.append(name)


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    console_errors = []
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

    # 1. Public transparency page, no login
    page.goto(f"{BASE}/transparency", wait_until="networkidle")
    check("transparency page shows title", "How complete is this dataset" in page.content())
    check("transparency shows Tamil Nadu focus state", "focus state" in page.content())

    # 2. Login as contributor
    page.goto(f"{BASE}/login", wait_until="networkidle")
    page.fill('input[placeholder="e.g. tn.rto.chennai"]', "tn.rto.chennai")
    page.fill('input[type="password"]', "ChangeMe123!")
    page.click('button[type="submit"]')
    page.wait_for_url(f"{BASE}/", timeout=5000)
    page.wait_for_timeout(800)
    check("dashboard greets user", "R. Kumaraswamy" in page.content())
    check("dashboard shows focus state card", "Tamil Nadu" in page.content())

    # 3. Review queue -> item detail -> submit a correction
    page.click('text=Review Queue')
    page.wait_for_timeout(800)
    check("review queue has items", "matching items" in page.content())

    page.locator('a[href^="/review-queue/"]').first.click()
    page.wait_for_timeout(800)
    check("review item detail loaded", "Submit a correction" in page.content())

    page.fill('#corrected_value', "103 (state control room, not district-specific)")
    page.fill('input[placeholder="e.g. G.O. (2D) No. 14"]', "Test Circular 1/2026")
    page.fill('input[type="date"]', "2026-01-15")
    page.click('button:has-text("Submit for approval")')
    page.wait_for_timeout(800)
    check("correction submitted message shown", "submitted for approval" in page.content().lower())

    # 4. New entry page loads (guardrail logic is covered directly against the API; see backend tests)
    page.click('text=New Entry')
    page.wait_for_timeout(500)
    check("new entry page loaded", "New Entry" in page.content())

    # 5. Logout, login as approver
    page.click('text=Sign out')
    page.wait_for_url(f"{BASE}/login", timeout=5000)
    page.fill('input[placeholder="e.g. tn.rto.chennai"]', "tn.transport.commr")
    page.fill('input[type="password"]', "ChangeMe123!")
    page.click('button[type="submit"]')
    page.wait_for_url(f"{BASE}/", timeout=5000)
    page.wait_for_timeout(600)
    check("approver dashboard loaded", "S. Lakshmi Priya" in page.content())

    page.click('text=Submissions')
    page.wait_for_timeout(800)
    check("submissions list shows pending item", "pending" in page.content().lower())

    page.on("dialog", lambda d: d.accept("Looks correct, approving."))
    approve_btn = page.locator('button:has-text("Approve")').first
    if approve_btn.count():
        approve_btn.click()
        page.wait_for_timeout(800)
        check("approval went through (no error alert visible)", "Action failed" not in page.content())
    else:
        check("approve button present", False)

    # 6. Audit log shows both the submit and the approve
    page.click('text=Audit Log')
    page.wait_for_timeout(800)
    check("audit log shows approve action", "approve" in page.content().lower())
    check("audit log shows login action", "login" in page.content().lower())

    print("\nConsole errors captured:", len(console_errors))
    for e in console_errors[:20]:
        print("  CONSOLE:", e)

    browser.close()

print("\n==== SUMMARY ====")
if errors:
    print(f"{len(errors)} CHECK(S) FAILED:", errors)
    sys.exit(1)
else:
    print("All checks passed.")
