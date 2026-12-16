// Hidden browser checks for the ui-tasks instances. Usage: node ui_checks.cjs ID INDEX_HTML_PATH
// Prints one JSON object: {"id", "checks": [{"name", "ok", "detail"}]}. Exit 0 when the checks ran, 2 when refused.
// Every check finds elements the way a user does (label, role, accessible name), never by id or class.
"use strict";
const { pathToFileURL } = require("node:url");
let chromium;
try {
  ({ chromium } = require("playwright"));
} catch (e) {
  console.error("refused: the playwright package cannot be loaded (npm install -g playwright, then npx playwright install chromium)");
  process.exit(2);
}

const [, , id, file] = process.argv;
const checks = [];

async function check(name, page, fn) {
  try {
    const detail = await fn(page);
    checks.push({ name, ok: true, detail: detail || "" });
  } catch (e) {
    checks.push({ name, ok: false, detail: String(e && e.message || e).split("\n")[0].slice(0, 200) });
  }
}

function expect(cond, what) {
  if (!cond) throw new Error(what);
}

async function alerts(page) {
  return (await page.getByRole("alert").allInnerTexts()).map((t) => t.trim()).filter(Boolean);
}

const SUITES = {
  "ui-signup-form": [
    ["three labelled fields, passwords hidden", async (p) => {
      expect(await p.getByLabel("Email", { exact: true }).count() === 1, "no single field labelled Email");
      expect(await p.getByLabel("Password", { exact: true }).getAttribute("type") === "password", "Password is not hidden");
      expect(await p.getByLabel("Confirm password", { exact: true }).getAttribute("type") === "password",
        "Confirm password is not hidden");
    }],
    ["button disabled until valid", async (p) => {
      const b = p.getByRole("button", { name: "Create account" });
      expect(await b.isDisabled(), "Create account is enabled on an empty form");
      await p.getByLabel("Email", { exact: true }).fill("a@b.co");
      await p.getByLabel("Password", { exact: true }).fill("longenough");
      await p.getByLabel("Confirm password", { exact: true }).fill("longenough");
      expect(await b.isEnabled(), "Create account stays disabled on a valid form");
      await p.getByLabel("Confirm password", { exact: true }).fill("different1");
      expect(await b.isDisabled(), "Create account is enabled with mismatched passwords");
    }],
    ["email rule: a@b and @b.co are refused, a@b.co is accepted", async (p) => {
      const email = p.getByLabel("Email", { exact: true });
      for (const bad of ["a@b", "@b.co", "a@@b.co"]) {
        await email.fill(bad);
        await email.blur();
        expect((await alerts(p)).includes("Enter a valid email address."), `no email error for ${bad}`);
      }
      await email.fill("a@b.co");
      await email.blur();
      expect(!(await alerts(p)).includes("Enter a valid email address."), "the email error stays for a@b.co");
    }],
    ["password and confirm errors on blur, gone once valid", async (p) => {
      const pw = p.getByLabel("Password", { exact: true });
      const cf = p.getByLabel("Confirm password", { exact: true });
      expect((await alerts(p)).length === 0, "an error shows before any field was left");
      await pw.fill("short");
      await pw.blur();
      expect((await alerts(p)).includes("Use at least 8 characters."), "no error for a 5-character password");
      await pw.fill("longenough");
      expect(!(await alerts(p)).includes("Use at least 8 characters."), "the password error stays once valid");
      await cf.fill("longenougH");
      await cf.blur();
      expect((await alerts(p)).includes("Passwords do not match."), "no mismatch error");
      await cf.fill("longenough");
      expect(!(await alerts(p)).includes("Passwords do not match."), "the mismatch error stays once they match");
    }],
    ["submit shows the welcome heading", async (p) => {
      await p.getByLabel("Email", { exact: true }).fill("Ana.Q@example.org");
      await p.getByLabel("Password", { exact: true }).fill("longenough");
      await p.getByLabel("Confirm password", { exact: true }).fill("longenough");
      await p.getByRole("button", { name: "Create account" }).click();
      expect(await p.getByRole("heading", { name: "Welcome, Ana.Q@example.org!" }).count() === 1, "no welcome heading");
      expect(await p.getByLabel("Email", { exact: true }).count() === 0, "the form is still shown");
    }],
  ],
  "ui-sortable-table": [
    ["rows in data order with formatted cells", async (p) => {
      const rows = await bodyRows(p);
      expect(JSON.stringify(rows.map((r) => r[0])) === JSON.stringify(["Apples", "bananas", "Cherries", "dates",
        "Elderberries", "Figs"]), `names ${JSON.stringify(rows.map((r) => r[0]))}`);
      expect(rows[0][1] === "€3.20" && rows[4][1] === "€15.00", `prices ${rows[0][1]}, ${rows[4][1]}`);
      expect(rows[1][2] === "Out of stock" && rows[0][2] === "12", `stock ${rows[1][2]}, ${rows[0][2]}`);
    }],
    ["name sorts without letter case, then descending", async (p) => {
      await header(p, "Name").click();
      let names = (await bodyRows(p)).map((r) => r[0]);
      expect(names.join() === "Apples,bananas,Cherries,dates,Elderberries,Figs", `ascending ${names}`);
      await header(p, "Name").click();
      names = (await bodyRows(p)).map((r) => r[0]);
      expect(names.join() === "Figs,Elderberries,dates,Cherries,bananas,Apples", `descending ${names}`);
    }],
    ["price sort is numeric and stable", async (p) => {
      await header(p, "Price").click();
      const names = (await bodyRows(p)).map((r) => r[0]);
      expect(names.join() === "bananas,Apples,dates,Figs,Cherries,Elderberries", `ascending ${names}`);
    }],
    ["aria-sort on the sorted header only", async (p) => {
      await header(p, "Stock").click();
      await header(p, "Stock").click();
      const sorts = await p.locator("thead th").evaluateAll((ths) => ths.map((t) => t.getAttribute("aria-sort")));
      expect(JSON.stringify(sorts) === JSON.stringify([null, null, "descending"]), `aria-sort ${JSON.stringify(sorts)}`);
    }],
    ["search filters without letter case and keeps the sort", async (p) => {
      await header(p, "Price").click();
      await header(p, "Price").click();
      await p.getByLabel("Search", { exact: true }).fill("E");
      const names = (await bodyRows(p)).map((r) => r[0]);
      expect(names.join() === "Elderberries,Cherries,dates,Apples", `filtered ${names}`);
      await p.getByLabel("Search", { exact: true }).fill("kiwi");
      const rows = await bodyRows(p);
      expect(rows.length === 1 && rows[0].join(" ").trim() === "No products found", `no-match rows ${JSON.stringify(rows)}`);
    }],
  ],
  "ui-confirm-dialog": [
    ["opening asks first and removes nothing", async (p) => {
      await p.getByRole("button", { name: "Delete Bread" }).click();
      const d = p.getByRole("dialog");
      expect(await d.count() === 1, "no single dialog");
      expect(await d.getAttribute("aria-modal") === "true", "aria-modal is not true");
      expect((await d.innerText()).includes("Delete Bread?"), "title is not Delete Bread?");
      expect(await p.getByText("Bread", { exact: false }).count() >= 1, "Bread was removed at once");
      expect(await focusedName(p) === "Cancel", `focus is on ${await focusedName(p)}`);
    }],
    ["Tab stays inside the dialog", async (p) => {
      await p.getByRole("button", { name: "Delete Milk" }).click();
      const seen = [];
      for (let i = 0; i < 4; i++) {
        await p.keyboard.press("Tab");
        seen.push(await focusedName(p));
      }
      await p.keyboard.press("Shift+Tab");
      seen.push(await focusedName(p));
      expect(seen.every((n) => n === "Delete" || n === "Cancel"), `focus left the dialog: ${seen}`);
    }],
    ["Escape and Cancel keep the item and restore focus", async (p) => {
      await p.getByRole("button", { name: "Delete Eggs" }).click();
      await p.keyboard.press("Escape");
      expect(await p.getByRole("dialog").count() === 0, "Escape did not close the dialog");
      expect(await focusedName(p) === "Delete Eggs", `focus after Escape: ${await focusedName(p)}`);
      await p.getByRole("button", { name: "Delete Eggs" }).click();
      await p.getByRole("button", { name: "Cancel" }).click();
      expect(await p.getByRole("dialog").count() === 0, "Cancel did not close the dialog");
      expect(await p.getByRole("button", { name: "Delete Eggs" }).count() === 1, "Cancel removed the item");
      expect(await focusedName(p) === "Delete Eggs", `focus after Cancel: ${await focusedName(p)}`);
    }],
    ["Delete removes the item and moves focus on", async (p) => {
      await p.getByRole("button", { name: "Delete Milk" }).click();
      await p.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
      expect(await p.getByRole("button", { name: "Delete Milk" }).count() === 0, "Milk is still listed");
      expect(await p.getByRole("dialog").count() === 0, "the dialog stayed open");
      expect(await focusedName(p) === "Delete Bread", `focus after delete: ${await focusedName(p)}`);
      await p.getByRole("button", { name: "Delete Eggs" }).click();
      await p.getByRole("dialog").getByRole("button", { name: "Delete", exact: true }).click();
      const tag = await p.evaluate(() => document.activeElement && document.activeElement.tagName);
      expect(tag === "H1", `focus after deleting the last item is on ${tag}`);
    }],
  ],
};

async function bodyRows(p) {
  return p.locator("tbody tr").evaluateAll((trs) => trs.map((tr) => [...tr.cells].map((c) => c.innerText.trim())));
}

function header(p, name) {
  return p.locator("thead").getByRole("button", { name, exact: true });
}

async function focusedName(p) {
  return p.evaluate(() => {
    const e = document.activeElement;
    return e ? (e.getAttribute("aria-label") || e.innerText || "").trim() : "";
  });
}

async function main() {
  const suite = SUITES[id];
  if (!suite || !file) {
    console.error(`refused: unknown id ${id} or no file`);
    process.exit(2);
  }
  const browser = await chromium.launch();
  try {
    for (const [name, fn] of suite) {
      const page = await browser.newPage();
      page.setDefaultTimeout(3000);
      await page.goto(pathToFileURL(file).href);
      await check(name, page, fn);
      await page.close();
    }
  } finally {
    await browser.close();
  }
  console.log(JSON.stringify({ id, checks }));
}

main().catch((e) => {
  console.error(`refused: ${String(e && e.message || e).split("\n")[0]}`);
  process.exit(2);
});
