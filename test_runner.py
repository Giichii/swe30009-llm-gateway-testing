"""
SWE30009 Software Testing and Reliability - Project
Automated functional testing of the LLM AI Gateway Dashboard using Selenium.

What this script does:
  1. Reads the test cases from a CSV file.
  2. Launches a web browser with Selenium.
  3. Opens the web application on localhost.
  4. Enters the usage values for each test case and clicks "Calculate Bill".
  5. Compares the actual result with the expected result.
  6. Prints PASS / FAIL in the console and saves a screenshot of the web page.
  7. Repeats for every test case, then writes an HTML test report.

Usage:
  uv run test_runner.py                 # run with Chrome (window visible)
  uv run test_runner.py --headless      # run without opening a browser window
  uv run test_runner.py --browser edge  # run with Microsoft Edge
"""

import argparse
import base64
import csv
import functools
import html
import http.server
import json
import os
import platform
import socketserver
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
MODEL_IDS = ["gpt-5-pro", "gpt-5", "gpt-5-mini", "gpt-5-nano",
             "gpt-4-1", "gpt-4o", "gpt-4o-mini", "o4-mini"]
TOLERANCE = 0.005  # money values are compared to the nearest cent
WAIT_SECONDS = 10

# ---------------------------------------------------------------- console colours
if os.name == "nt":
    os.system("")  # turns on ANSI colour support in the Windows console
GREEN, RED, YELLOW, CYAN, BOLD, RESET = (
    "\033[92m", "\033[91m", "\033[93m", "\033[96m", "\033[1m", "\033[0m")


# ---------------------------------------------------------------- helpers
def parse_args():
    parser = argparse.ArgumentParser(description="Selenium tests for the LLM AI Gateway Dashboard")
    parser.add_argument("--url", default="http://localhost:8000/index.html", help="web app URL")
    parser.add_argument("--csv", default=str(BASE_DIR / "test_cases.csv"), help="test case CSV file")
    parser.add_argument("--browser", default="chrome", choices=["chrome", "edge"])
    parser.add_argument("--headless", action="store_true",
                        help="run without a visible browser window (always on in CI)")
    parser.add_argument("--out", default=str(BASE_DIR / "test-results"), help="output folder")
    return parser.parse_args()


def read_test_cases(csv_path):
    """Read all test cases from the CSV file into a list of dictionaries."""
    path = Path(csv_path)
    if not path.exists():
        sys.exit(f"{RED}ERROR: test case file not found: {path}{RESET}")
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        sys.exit(f"{RED}ERROR: no test cases found in {path}{RESET}")
    missing = [c for c in ["test_id", "description", *MODEL_IDS, "batch",
                           "expected_total", "expected_error"] if c not in rows[0]]
    if missing:
        sys.exit(f"{RED}ERROR: CSV is missing columns: {', '.join(missing)}{RESET}")
    return rows


def server_is_up(url):
    try:
        urllib.request.urlopen(url, timeout=2)
        return True
    except Exception:
        return False


def start_local_server(port):
    """Serve the web folder on localhost if no server is running yet."""
    handler = functools.partial(QuietHandler, directory=str(WEB_DIR))
    httpd = QuietServer(("127.0.0.1", port), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):  # keep the console output clean
        pass


class QuietServer(socketserver.ThreadingTCPServer):
    """Handles requests in parallel and ignores harmless disconnects.

    Browsers often close keep-alive connections early. On Windows this raises
    ConnectionResetError (WinError 10054) inside the server, which is not a
    test failure, so it is not printed.
    """
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError,
                                          BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def create_driver(browser, headless):
    """Launch the browser. Selenium Manager downloads the matching driver automatically."""
    if browser == "edge":
        options = webdriver.EdgeOptions()
    else:
        options = webdriver.ChromeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1280,1000")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    driver = webdriver.Edge(options=options) if browser == "edge" else webdriver.Chrome(options=options)
    driver.set_page_load_timeout(30)
    return driver


def money_to_float(text):
    """Convert 'RM 1,234.56' into 1234.56."""
    return float(text.replace("RM", "").replace(",", "").strip())


def save_screenshot(driver, path):
    """Save a full-page screenshot so the final bill is always included.

    Chrome and Edge can capture the whole page through the DevTools protocol,
    even when the visible window is shorter than the page. If that is not
    available, the window is resized to fit the page instead.
    """
    try:
        width = driver.execute_script("return document.documentElement.scrollWidth")
        height = driver.execute_script("return document.documentElement.scrollHeight")
        shot = driver.execute_cdp_cmd("Page.captureScreenshot", {
            "format": "png", "captureBeyondViewport": True,
            "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": 1}})
        Path(path).write_bytes(base64.b64decode(shot["data"]))
        return
    except (WebDriverException, AttributeError, KeyError):
        pass  # fall back to resizing the window
    try:
        height = driver.execute_script("return document.documentElement.scrollHeight")
        driver.set_window_size(1280, min(height + 140, 3000))
        driver.execute_script("window.scrollTo(0, 0)")
        time.sleep(0.3)
    except WebDriverException:
        pass
    driver.save_screenshot(str(path))
    driver.set_window_size(1280, 1000)


# ---------------------------------------------------------------- one test case
def run_test_case(driver, url, case, shot_dir):
    """Run one test case and return a result dictionary."""
    test_id = case["test_id"].strip()
    expected_total = case["expected_total"].strip()
    expected_error = case["expected_error"].strip()
    batch = [b.strip() for b in case["batch"].split(";") if b.strip()]
    result = {"id": test_id, "description": case["description"].strip(),
              "expected": expected_total or f'Error: "{expected_error}"',
              "actual": "", "status": "FAIL", "reason": "", "seconds": 0.0,
              "screenshot": f"screenshots/{test_id}.png"}
    start = time.perf_counter()

    try:
        # (c) navigate to the web application
        driver.get(url)
        wait = WebDriverWait(driver, WAIT_SECONDS)
        wait.until(EC.presence_of_element_located((By.ID, f"usage-{MODEL_IDS[-1]}")))

        # (d) enter the test data
        for model in MODEL_IDS:
            value = case.get(model, "").strip()
            field = driver.find_element(By.ID, f"usage-{model}")
            field.clear()
            if value:
                field.send_keys(value)

        if batch == ["ALL"]:
            driver.find_element(By.ID, "batch-all").click()
        else:
            for model in batch:
                if model not in MODEL_IDS:
                    raise ValueError(f"unknown model in batch column: {model}")
                box = driver.find_element(By.ID, f"batch-{model}")
                if not box.is_selected():
                    box.click()

        driver.find_element(By.ID, "calculate-btn").click()

        # wait for either the bill summary or an error message to appear
        wait.until(lambda d: d.find_element(By.ID, "summary-card").is_displayed()
                   or d.find_element(By.ID, "error-msg").is_displayed())

        # (e) compare actual result with expected result
        error_box = driver.find_element(By.ID, "error-msg")
        if error_box.is_displayed():
            actual_error = error_box.text.strip()
            result["actual"] = f'Error: "{actual_error}"'
            if expected_error and expected_error.lower() in actual_error.lower():
                result["status"] = "PASS"
            elif expected_error:
                result["reason"] = "Error message does not match the expected message"
            else:
                result["reason"] = "Unexpected error message shown instead of a bill"
        else:
            actual_total = money_to_float(driver.find_element(By.ID, "total-amount").text)
            result["actual"] = f"{actual_total:.2f}"
            if expected_error:
                result["reason"] = "A bill was calculated but an error message was expected"
            elif abs(actual_total - float(expected_total)) <= TOLERANCE:
                result["status"] = "PASS"
            else:
                result["reason"] = (f"Total is RM {actual_total:.2f}, "
                                    f"expected RM {float(expected_total):.2f}")

    except TimeoutException:
        result["status"] = "ERROR"
        result["reason"] = f"Page did not respond within {WAIT_SECONDS} seconds"
    except (WebDriverException, ValueError) as exc:
        result["status"] = "ERROR"
        result["reason"] = str(exc).splitlines()[0][:200]

    # screenshot of the web page showing the final bill (or error)
    try:
        save_screenshot(driver, shot_dir / f"{test_id}.png")
    except WebDriverException:
        result["screenshot"] = ""

    result["seconds"] = round(time.perf_counter() - start, 2)
    return result


def print_result(r):
    colour = GREEN if r["status"] == "PASS" else (YELLOW if r["status"] == "ERROR" else RED)
    print(f"{BOLD}{r['id']}{RESET}  {r['description']}")
    print(f"      Expected : {r['expected']}")
    print(f"      Actual   : {r['actual'] or '-'}")
    line = f"      Result   : {colour}{BOLD}{r['status']}{RESET}  ({r['seconds']:.2f}s)"
    if r["reason"]:
        line += f"  {colour}- {r['reason']}{RESET}"
    print(line + "\n")


# ---------------------------------------------------------------- report
def write_reports(results, info, out_dir):
    (out_dir / "results.json").write_text(
        json.dumps({"info": info, "results": results}, indent=2), encoding="utf-8")
    (out_dir / "report.html").write_text(build_html(results, info), encoding="utf-8")
    summary_md = build_markdown(results, info)
    (out_dir / "report.md").write_text(summary_md, encoding="utf-8")
    # show the summary on the GitHub Actions run page as well
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(summary_md)


def build_markdown(results, info):
    passed = sum(r["status"] == "PASS" for r in results)
    lines = [f"## Test Report - {info['os']} / {info['browser']}", "",
             f"**{passed}/{len(results)} passed** in {info['total_seconds']:.2f}s", "",
             "| Test | Description | Expected | Actual | Status | Time (s) |",
             "|---|---|---|---|---|---|"]
    for r in results:
        icon = "✅" if r["status"] == "PASS" else "❌"
        lines.append(f"| {r['id']} | {r['description']} | {r['expected']} | {r['actual']} "
                     f"| {icon} {r['status']} | {r['seconds']:.2f} |")
    return "\n".join(lines) + "\n"


def build_html(results, info):
    total = len(results)
    passed = sum(r["status"] == "PASS" for r in results)
    failed = sum(r["status"] == "FAIL" for r in results)
    errors = total - passed - failed
    pass_pct = passed / total * 100
    fail_pct = failed / total * 100
    slowest = max(r["seconds"] for r in results) or 1
    esc = html.escape

    rows = "".join(f"""
      <tr>
        <td><b>{esc(r['id'])}</b></td><td>{esc(r['description'])}</td>
        <td>{esc(r['expected'])}</td><td>{esc(r['actual'] or '-')}</td>
        <td><span class="pill {r['status'].lower()}">{r['status']}</span></td>
        <td class="num">{r['seconds']:.2f}</td>
        <td>{f'<a href="{r["screenshot"]}">view</a>' if r['screenshot'] else '-'}</td>
      </tr>""" for r in results)

    bars = "".join(f"""
      <div class="bar-row"><span>{esc(r['id'])}</span>
        <div class="bar"><div class="fill {r['status'].lower()}" style="width:{r['seconds'] / slowest * 100:.1f}%"></div></div>
        <span class="num">{r['seconds']:.2f}s</span></div>""" for r in results)

    not_passed = [r for r in results if r["status"] != "PASS"]
    failures = ("<p class='ok'>No failed test cases. 🎉</p>" if not not_passed else
                "<ul>" + "".join(f"<li><b>{esc(r['id'])}</b> - {esc(r['reason'])}</li>"
                                 for r in not_passed) + "</ul>")

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Test Report - LLM AI Gateway</title>
<style>
 body {{ font-family: Segoe UI, Arial, sans-serif; background:#f4f6fb; color:#1f2937; margin:0; }}
 header {{ background:linear-gradient(90deg,#312e81,#4f46e5); color:#fff; padding:20px 40px; }}
 header h1 {{ margin:0; font-size:22px; }} header p {{ margin:4px 0 0; opacity:.85; font-size:13px; }}
 main {{ max-width:1100px; margin:24px auto; padding:0 20px; }}
 .cards {{ display:grid; grid-template-columns:repeat(5,1fr); gap:14px; }}
 .card {{ background:#fff; border:1px solid #e5e7eb; border-radius:12px; padding:16px 20px; margin-bottom:20px; }}
 .stat .n {{ font-size:28px; font-weight:700; }} .stat .l {{ color:#6b7280; font-size:13px; }}
 .green {{ color:#059669; }} .red {{ color:#dc2626; }} .amber {{ color:#d97706; }}
 .charts {{ display:grid; grid-template-columns:280px 1fr; gap:20px; }}
 .donut {{ width:180px; height:180px; border-radius:50%; margin:10px auto;
   background:conic-gradient(#10b981 0 {pass_pct:.1f}%, #ef4444 {pass_pct:.1f}% {pass_pct + fail_pct:.1f}%, #f59e0b {pass_pct + fail_pct:.1f}% 100%);
   display:grid; place-items:center; }}
 .donut div {{ width:110px; height:110px; background:#fff; border-radius:50%; display:grid; place-items:center;
   font-size:22px; font-weight:700; }}
 .legend {{ text-align:center; font-size:13px; }} .legend span {{ margin:0 6px; }}
 .bar-row {{ display:grid; grid-template-columns:50px 1fr 60px; gap:10px; align-items:center; margin:6px 0; font-size:13px; }}
 .bar {{ background:#f3f4f6; border-radius:6px; height:14px; overflow:hidden; }}
 .fill {{ height:100%; }} .fill.pass {{ background:#10b981; }} .fill.fail {{ background:#ef4444; }} .fill.error {{ background:#f59e0b; }}
 table {{ width:100%; border-collapse:collapse; font-size:14px; }}
 th, td {{ padding:9px 10px; border-bottom:1px solid #e5e7eb; text-align:left; }}
 th {{ background:#f9fafb; color:#6b7280; font-size:12px; text-transform:uppercase; }}
 .num {{ text-align:right; }}
 .pill {{ padding:3px 10px; border-radius:999px; font-size:12px; font-weight:700; }}
 .pill.pass {{ background:#d1fae5; color:#047857; }} .pill.fail {{ background:#fee2e2; color:#b91c1c; }}
 .pill.error {{ background:#fef3c7; color:#b45309; }}
 h2 {{ font-size:17px; margin:0 0 12px; }} .ok {{ color:#059669; }}
 .env td {{ border:none; padding:3px 10px 3px 0; }}
</style></head>
<body>
<header><h1>Automated Test Report - LLM AI Gateway Dashboard</h1>
<p>Generated {esc(info['generated'])} &middot; {esc(info['os'])} &middot; {esc(info['browser'])}</p></header>
<main>
 <div class="cards">
  <div class="card stat"><div class="n">{total}</div><div class="l">Total tests</div></div>
  <div class="card stat"><div class="n green">{passed}</div><div class="l">Passed</div></div>
  <div class="card stat"><div class="n red">{failed}</div><div class="l">Failed</div></div>
  <div class="card stat"><div class="n amber">{errors}</div><div class="l">Errors</div></div>
  <div class="card stat"><div class="n">{info['total_seconds']:.1f}s</div><div class="l">Total time</div></div>
 </div>
 <div class="charts">
  <div class="card"><h2>Pass rate</h2>
   <div class="donut"><div>{pass_pct:.0f}%</div></div>
   <div class="legend"><span class="green">■ Pass</span><span class="red">■ Fail</span><span class="amber">■ Error</span></div>
  </div>
  <div class="card"><h2>Execution time per test case</h2>{bars}</div>
 </div>
 <div class="card"><h2>Failed test cases</h2>{failures}</div>
 <div class="card"><h2>Test case results</h2>
  <table><thead><tr><th>ID</th><th>Description</th><th>Expected (RM)</th><th>Actual (RM)</th>
  <th>Status</th><th class="num">Time (s)</th><th>Screenshot</th></tr></thead><tbody>{rows}</tbody></table>
 </div>
 <div class="card"><h2>Environment</h2><table class="env">
  <tr><td><b>Operating system</b></td><td>{esc(info['os'])}</td></tr>
  <tr><td><b>Browser</b></td><td>{esc(info['browser'])}</td></tr>
  <tr><td><b>Python</b></td><td>{esc(info['python'])}</td></tr>
  <tr><td><b>Application URL</b></td><td>{esc(info['url'])}</td></tr>
 </table></div>
</main></body></html>"""


# ---------------------------------------------------------------- main
def main():
    args = parse_args()
    headless = args.headless or os.environ.get("CI") == "true"
    out_dir = Path(args.out)
    shot_dir = out_dir / "screenshots"
    shot_dir.mkdir(parents=True, exist_ok=True)

    # (a) read the test cases from the CSV file
    cases = read_test_cases(args.csv)
    print(f"\n{CYAN}{BOLD}LLM AI Gateway Dashboard - Selenium Test Run{RESET}")
    print(f"Loaded {len(cases)} test cases from {Path(args.csv).name}\n")

    # make sure the web application is reachable (start a local server if needed)
    httpd = None
    if not server_is_up(args.url):
        port = int(args.url.split(":")[2].split("/")[0]) if args.url.count(":") >= 2 else 8000
        print(f"{YELLOW}No web server found at {args.url} - starting one on port {port}{RESET}\n")
        httpd = start_local_server(port)
        if not server_is_up(args.url):
            sys.exit(f"{RED}ERROR: could not reach {args.url}{RESET}")

    # (b) launch the browser
    try:
        driver = create_driver(args.browser, headless)
    except WebDriverException as exc:
        sys.exit(f"{RED}ERROR: could not start {args.browser}: {str(exc).splitlines()[0]}{RESET}")

    browser_name = f"{driver.capabilities.get('browserName', args.browser)} " \
                   f"{driver.capabilities.get('browserVersion', '')}".strip()
    results = []
    run_start = time.perf_counter()
    try:
        # (c)-(g) run every test case
        for case in cases:
            result = run_test_case(driver, args.url, case, shot_dir)
            results.append(result)
            print_result(result)  # (f) display pass/fail status
    finally:
        driver.quit()
        if httpd:
            httpd.shutdown()

    total_seconds = round(time.perf_counter() - run_start, 2)
    passed = sum(r["status"] == "PASS" for r in results)
    colour = GREEN if passed == len(results) else RED
    print("=" * 60)
    print(f"{BOLD}SUMMARY:{RESET} {colour}{BOLD}{passed}/{len(results)} passed{RESET}, "
          f"{len(results) - passed} not passed, total time {total_seconds:.2f}s")
    print("=" * 60)

    info = {"generated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "os": f"{platform.system()} {platform.release()}",
            "browser": browser_name, "python": platform.python_version(),
            "url": args.url, "total_seconds": total_seconds}
    write_reports(results, info, out_dir)
    print(f"Report saved to {out_dir / 'report.html'}\n")

    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
