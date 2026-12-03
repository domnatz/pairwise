import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const workspace = "Northstar Finance";
const demo = "November reconciliation";

async function openDemo(page: Page, path = "/") {
  await page.goto(path);
  await expect(page.getByRole("textbox", { name: "Email" })).toHaveCount(0);
  await expect(
    page.getByRole("heading", { name: "Reconciliation overview" }),
  ).toBeVisible();
  await expect(
    page.getByLabel("Workspace", { exact: true }).locator("option"),
  ).toHaveText(workspace);
}

test("selected run, review detail, and audit are usable", async ({ page }) => {
  await openDemo(page, "/login");
  const demoLink = page.getByRole("link", { name: "Open " + demo });
  await expect(demoLink).toBeVisible();
  const screenshots = process.env.PAIRWISE_SCREENSHOTS;
  if (screenshots) {
    await mkdir(screenshots, { recursive: true });
    await page.getByLabel("Selected run").selectOption({ label: demo });
    await expect(
      page.getByText("Matched coverage", { exact: true }),
    ).toBeVisible();
    await page.screenshot({ path: join(screenshots, "overview.png") });
  }
  await demoLink.click();
  await expect(page.getByLabel("Record source")).toHaveValue("bank");
  await page.getByRole("button", { name: "Needs review", exact: true }).click();
  await page.getByRole("button", { name: "ACH-41", exact: true }).click();
  await page.getByRole("radio", { name: /INV-41/ }).check();
  await expect(
    page.getByText("Heuristic score on a 0–100 scale."),
  ).toBeVisible();
  if (screenshots)
    await page.screenshot({ path: join(screenshots, "review.png") });
  await page.getByRole("link", { name: "Reports", exact: true }).last().click();
  await page.getByRole("button", { name: "Audit history" }).click();
  await expect(
    page.getByRole("heading", { name: "Decision history" }),
  ).toBeVisible();
  await expect(page.getByRole("cell", { name: "Run created" })).toBeVisible();
  if (screenshots)
    await page.screenshot({ path: join(screenshots, "audit.png") });

  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Navigation menu" }).click();
  await page
    .getByRole("navigation", { name: "Main navigation" })
    .getByRole("link", { name: "Workspace", exact: true })
    .click();
  await page.getByRole("button", { name: "Needs review", exact: true }).click();
  const mobileRecord = page.getByRole("button", {
    name: "ACH-41",
    exact: true,
  });
  await mobileRecord.focus();
  await page.keyboard.press("Enter");
  const mobileDetails = page.getByRole("dialog", { name: "Record detail" });
  await expect(mobileDetails).toBeVisible();
  await expect(
    mobileDetails.getByRole("button", { name: "Close record details" }),
  ).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(mobileDetails).toHaveCount(0);
  await expect(mobileRecord).toBeFocused();
});

test("exception drill-down agrees with dashboard and reports cover both sources", async ({
  page,
}) => {
  await openDemo(page);
  const tile = page.getByRole("link", { name: "Missing counterpart 3" });
  await tile.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("Record source")).toHaveValue("all");
  await expect(page.getByLabel("Exception category")).toHaveValue(
    "missing_counterpart",
  );
  const records = page.getByRole("table");
  await expect(records.getByRole("row")).toHaveCount(4);
  await expect(
    records.getByRole("cell", { name: "Bank", exact: true }),
  ).toHaveCount(2);
  await expect(
    records.getByRole("cell", { name: "Internal", exact: true }),
  ).toHaveCount(1);

  const runPath = new URL(page.url()).pathname.split("/reconcile")[0];
  const detail = await page.request.get("/api/v1" + runPath);
  expect(detail.ok()).toBeTruthy();
  const { summary } = await detail.json();
  await page.getByRole("main").getByRole("link", { name: "Reports" }).click();
  const breakdown = page.getByRole("table", { name: "Records by source" });
  for (const source of ["Bank", "Internal"]) {
    const totals = summary[source.toLowerCase()];
    const row = breakdown.getByRole("row").filter({
      has: page.getByRole("rowheader", { name: source, exact: true }),
    });
    await expect(row.getByRole("cell")).toHaveText(
      ["eligible", "matched", "needs_review", "unmatched", "excluded"].map(
        (field) => String(totals[field]),
      ),
    );
  }
});

test("create, import, approve, undo, export, and delete a run", async ({
  page,
  request,
}) => {
  const runName = "Browser reconciliation " + Date.now();
  await openDemo(page);
  await page
    .getByRole("main")
    .getByRole("link", { name: "New reconciliation" })
    .click();
  await page.getByLabel("Run name").fill(runName);
  await page.getByRole("button", { name: "Continue to upload" }).click();
  await expect(
    page.getByRole("heading", { name: "Upload source files" }),
  ).toBeVisible();
  const runId = page.url().split("/").at(-2);
  const header = "Date,Reference,Description,Amount\n";
  try {
    await page.getByLabel("Bank transactions", { exact: true }).setInputFiles({
      name: "bank.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        header +
          "2026-11-24,B-1,Meridian Workshop settlement,45.32\n2026-11-31,BAD,Invalid date,1.00\n",
      ),
    });
    await expect(page.getByText("bank.csv", { exact: true })).toBeVisible();
    await page.getByLabel("Internal records", { exact: true }).setInputFiles({
      name: "internal.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        header + "2026-11-23,I-1,Meridian Workshop settlement,45.32\n",
      ),
    });
    await expect(page.getByText("internal.csv", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Continue to mapping" }).click();
    await page.getByRole("button", { name: "Validate and preview" }).click();
    await expect(
      page.getByText("Date: use the selected date format."),
    ).toBeVisible();
    await page.getByLabel("Explicitly exclude the 1 invalid row(s)").check();
    await page.getByRole("button", { name: "Confirm bank source" }).click();
    await expect(page.getByText("internal.csv", { exact: true })).toBeVisible();
    await expect(
      page.getByRole("button", { name: /Bank transactions.*✓/ }),
    ).toBeVisible();
    await page.reload();
    await expect(
      page.getByRole("heading", { name: "Map and validate" }),
    ).toBeVisible();
    await expect(
      page.getByRole("button", { name: "Internal records" }),
    ).toHaveAttribute("aria-pressed", "true");
    await page.getByRole("button", { name: "Validate and preview" }).click();
    await page.getByRole("button", { name: "Confirm internal source" }).click();
    await page.getByLabel(/acknowledge any excluded rows/).check();
    await page.getByRole("button", { name: "Run reconciliation" }).click();
    await page.getByRole("link", { name: "Open workspace" }).click();
    await page.getByRole("button", { name: "B-1", exact: true }).click();
    await page.getByRole("radio", { name: /I-1/ }).check();
    await page.getByRole("button", { name: "Approve match" }).click();
    await page.getByLabel("Note (optional)").fill("Verified posting");
    await page.getByRole("button", { name: "Confirm approve match" }).click();
    await expect(page.getByText("Match approved.")).toBeVisible();
    await page.getByRole("button", { name: "Undo match" }).click();
    await page.getByLabel("Reason").fill("Reopen for a second review");
    await page.getByRole("button", { name: "Confirm undo match" }).click();
    await expect(
      page.getByText("Match reversed. Both records reopened."),
    ).toBeVisible();
    await page
      .getByRole("link", { name: "Reports", exact: true })
      .last()
      .click();
    await expect(page.getByText(/Unresolved records remain/)).toBeVisible();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "Export XLSX" }).click();
    expect((await download).suggestedFilename()).toMatch(
      /pairwise-results-.*\.xlsx/,
    );
    await page.getByRole("button", { name: "Audit history" }).click();
    await expect(
      page.getByRole("cell", { name: "Reopen for a second review" }),
    ).toBeVisible();
    await page.getByRole("link", { name: "Run options" }).click();
    await page.getByRole("button", { name: "Delete run" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Delete run" })
      .click();
    await expect(
      page.getByRole("heading", { name: "Reconciliation overview" }),
    ).toBeVisible();
    await expect(
      page.getByRole("link", { name: runName, exact: true }),
    ).toHaveCount(0);
  } finally {
    if (runId) await page.request.delete("/api/v1/runs/" + runId);
    expect((await request.get("/api/v1/runs/" + runId)).status()).toBe(401);
  }
});
