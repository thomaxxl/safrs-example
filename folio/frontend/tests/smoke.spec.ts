import { test, expect, type Page } from "@playwright/test";
async function openFilters(page: Page) {
  await page.getByRole("button", { name: "Transaction filters" }).click();
  await expect(
    page.getByRole("dialog", { name: "Transaction filters" }),
  ).toBeVisible();
}
async function applyFilters(page: Page) {
  await page.getByRole("button", { name: /Apply filters/ }).click();
}
async function reconcile(page: Page, state: string) {
  await openFilters(page);
  await page.getByLabel("Reconciliation type").selectOption(state);
  await applyFilters(page);
}
async function openDocumentGallery(page: Page) {
  await page.getByRole("navigation", { name: "Accounting sections" })
    .getByRole("button", { name: "Documents" }).click();
  await page.getByRole("group", { name: "Document layout" })
    .getByRole("button", { name: "Gallery" }).click();
}

test("Review menu groups the queue, findings and reports and supports keyboard navigation", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "Accounting sections" });
  const trigger = nav.getByRole("button", { name: "Review", exact: true });
  const menu = page.getByRole("menu", { name: "Review" });
  await expect(trigger).toBeVisible();
  await expect(nav.getByRole("button", { name: /Review queue|Findings|Reports|Gallery/ })).toHaveCount(0);
  await trigger.press("ArrowDown");
  await expect(menu.getByRole("menuitem")).toHaveText(["Review queue", "Findings", "Reports"]);
  await expect(menu.getByRole("menuitem", { name: "Review queue" })).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page.locator("h1")).toContainText("Findings");
  await expect(trigger).toHaveClass(/active/);
  await trigger.click();
  await expect(menu.getByRole("menuitem", { name: "Findings" })).toHaveAttribute("aria-current", "page");
  await page.keyboard.press("Escape");
  await expect(trigger).toBeFocused();
  for (const [label, view] of [["Reports", "reports"], ["Review queue", "queue"]]) {
    await trigger.click();
    await menu.getByRole("menuitem", { name: label }).click();
    await expect(page.locator("h1")).toContainText(label);
    await expect(page).toHaveURL(new RegExp("view=" + view));
    await expect(trigger).toHaveAttribute("aria-expanded", "false");
  }
});

test("mobile Documents switches layouts and keeps filters and gallery bookmarks", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?view=queue");
  const nav = page.getByRole("navigation", { name: "Accounting sections" });
  const docs = nav.getByRole("button", { name: "Documents" });
  const layout = page.getByRole("group", { name: "Document layout" });
  await nav.getByRole("button", { name: "Review", exact: true }).click();
  await page.getByRole("menuitem", { name: "Reports" }).click();
  await expect(page.locator("h1")).toContainText("Reports");
  await docs.click();
  const search = page.getByPlaceholder("Search documents");
  await search.fill("Shop");
  await page.getByLabel("Filter by type").selectOption("receipt");
  await expect(page.locator(".row")).toHaveCount(1);
  await layout.getByRole("button", { name: "Gallery" }).click();
  await expect(page.locator(".tile")).toHaveCount(1);
  await expect(search).toHaveValue("Shop");
  await expect(page.getByLabel("Filter by type")).toHaveValue("receipt");
  await expect(docs).toHaveAttribute("aria-current", "page");
  await expect(page.locator("h1")).toContainText("Documents");
  await expect(page).toHaveURL(/view=gallery/);
  await page.getByLabel("File format").selectOption("pdf");
  await expect(page.locator(".tile")).toHaveCount(0);
  await layout.getByRole("button", { name: "List" }).click();
  await expect(page.locator(".row")).toHaveCount(1);
  await expect(search).toHaveValue("Shop");
  await expect(page).toHaveURL(/view=documents/);
  await page.goBack();
  await expect(page.getByLabel("File format")).toHaveValue("pdf");
  await page.reload();
  await expect(layout.getByRole("button", { name: "Gallery" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".tile")).toHaveCount(2);
  await page.setViewportSize({ width: 320, height: 720 });
  expect(await page.locator(".gallerybar").evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
});

test("canceling a layout or review change keeps the document draft", async ({ page }) => {
  await page.goto("/?view=documents");
  await page.locator("#note").fill("Unsaved review note");
  page.on("dialog", dialog => dialog.dismiss());
  await page.getByRole("group", { name: "Document layout" }).getByText("Gallery").click();
  await expect(page.getByTitle("List view")).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Review", exact: true }).click();
  await page.getByRole("menuitem", { name: "Reports" }).click();
  await expect(page.locator("#note")).toHaveValue("Unsaved review note");
  await expect(page).toHaveURL(/view=documents/);
});

test("review evidence, reopen and inspect a PDF and image", async ({
  page,
}) => {
  await page.goto("/?view=queue");
  await page.locator(".issue.findings").first().click();
  await expect(page.locator(".tasktext").first()).toContainText(
    "Compare each original",
  );
  await expect(page.locator(".tasktext").last()).toContainText(
    "Compare amount",
  );
  await expect(page.locator(".row")).toHaveCount(1);
  await expect(page.locator(".evidence .sheet img")).toBeVisible();
  await expect(page.locator("h1")).toContainText("Findings");
  await page.getByTitle("Next evidence").click();
  await expect(page.locator(".evidencehead select")).toHaveValue("1");
  await expect(page.locator(".evidence .sheet img")).toBeVisible();
  await expect(page.locator("h1")).toContainText("Findings");
  await expect(page.locator(".tasktext").last()).toContainText("Confirm date");
  await expect(page.locator("small.code")).toContainText(
    "DOC-" + "1".repeat(16),
  );
  await page.locator(".taskrecords button").first().click();
  await expect(page.locator("small.code")).toContainText(
    "DOC-" + "0".repeat(16),
  );
  await expect(page.locator(".evidencehead select")).toHaveValue("0");
  await page.fill("#note", "Verify identity");
  await page.getByTitle("Flag for follow-up").click();
  await expect(page.getByTitle("Remove flag")).toBeVisible();
  await page.getByText("Flagged", { exact: true }).click();
  await expect(page.locator(".row")).toHaveCount(1);
  await page.getByText("Mark reviewed").click();
  await expect(page.locator(".row")).toHaveCount(0);
  await page.reload();
  await page.getByText("Reviewed", { exact: true }).click();
  await expect(page.locator("#note")).toHaveValue("Verify identity");
  await page.getByText("Reopen review").click();
  await expect(page.locator(".row")).toHaveCount(0);
  await openDocumentGallery(page);
  await expect(page.locator(".thumb img")).toHaveCount(2);
  await page.getByLabel("File format").selectOption("pdf");
  const tile = page.locator(".tile");
  await expect(tile).toHaveCount(1);
  expect(await tile.evaluate((el) => el.clientHeight)).toBeGreaterThan(200);
  expect(
    await tile
      .locator("img")
      .evaluate((img: HTMLImageElement) => img.naturalHeight),
  ).toBeLessThanOrEqual(420);
  await tile.click();
  await expect(page.locator("dialog .pages")).toHaveText("1 / 2");
  const first = await page.locator("dialog img").getAttribute("src");
  await page.getByTitle("Next page").click();
  await expect(page.locator("dialog .pages")).toHaveText("2 / 2");
  await expect
    .poll(async () => {
      const src = await page.locator("dialog img").getAttribute("src");
      return !!src && src !== first;
    })
    .toBe(true);
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("File format").selectOption("image");
  await tile.click();
  await expect(page.locator("dialog img")).toBeVisible();
  await page.getByText("Open review").click();
  await expect(page.locator(".inspector h2")).toHaveText("Shop");
});

test("trade sections separate customer invoices, supplier invoices and receipts", async ({
  page,
}) => {
  await page.goto("/?view=income");
  await expect(page.locator(".row")).toHaveCount(1);
  await expect(page.locator(".row")).toContainText("Client BV");
  await page.locator("nav").getByText("Costs").click();
  await expect(page.locator(".row")).toHaveCount(2);
  await page.getByTitle("Grid view").click();
  await expect(page.locator(".tile")).toHaveCount(2);
  await page.getByLabel("Filter by type").selectOption("receipt");
  await page.locator(".tile").click();
  await page.getByText("Open review").click();
  await expect(page.locator("h1")).toContainText("Costs");
  await expect(page.locator(".inspector h2")).toHaveText("Shop");
});

test("dashboard opens the outstanding invoice and trade views default to the list", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.locator(".metric strong").first()).toHaveText("€400.00");
  await expect(page.locator(".balancehead b").first()).toHaveText("€230.00");
  await page.locator(".balances button").click();
  await expect(page.locator("h1")).toContainText("Income");
  await expect(page.locator(".inspector h2")).toHaveText("Client BV");
  await page
    .getByRole("group", { name: "Document layout" })
    .getByText("Gallery")
    .click();
  await page.locator("nav").getByText("Costs").click();
  await expect(page.getByTitle("List view")).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.locator(".row")).toHaveCount(2);
});

test("Komptine comparisons stay with the period and open verified drafts and evidence", async ({
  page,
}) => {
  const panel = page.getByRole("region", { name: "Komptine comparison" });
  await page.goto("/");
  await expect(panel).toContainText("€359.75");
  await expect(page.locator(".metric strong").first()).toHaveText("€400.00");
  await panel.locator("summary").click();
  await expect(panel).toContainText("Confirm the VAT basis.");
  const rows = panel.locator("tbody tr");
  await expect(rows.first().locator("td")).toHaveText([
    "€400.00", "€395.00", "-€5.00",
  ]);
  await expect(rows.last().locator("td")).toHaveText([
    "Unavailable", "€0.00", "Unavailable",
  ]);
  const draft = panel.getByRole("button", { name: /VAT draft/ });
  await page.route("**/Period/1/komptine_draft**", (route) => route.abort(), {
    times: 1,
  });
  await draft.click();
  await expect(panel.getByRole("alert")).toContainText("Could not verify the draft.");
  await panel.getByRole("button", { name: "Reload comparison" }).click();
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    draft.click(),
  ]);
  expect(download.suggestedFilename()).toBe("vat-draft.xml");
  expect(await download.failure()).toBeNull();
  await panel.getByRole("button", { name: /Shop City/ }).click();
  await expect(page.locator("h1")).toContainText("Transactions");
  await expect(page.locator(".inspector h2")).toHaveText("Shop City");
  await page.goBack();
  await page.setViewportSize({ width: 390, height: 844 });
  await panel.locator("summary").click();
  expect(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
  expect(
    await panel.locator(".vatRows").evaluate((el) => el.scrollWidth <= el.clientWidth),
  ).toBe(true);
  await panel.getByRole("button", { name: /DOC-1111111111111111/ }).click();
  await expect(page.locator("h1")).toContainText("Documents");
  await expect(page.locator(".inspector h2")).toHaveText("Shop");
  await page.goBack();
  await expect(panel).toBeVisible();
  const period = page.getByLabel("Period", { exact: true });
  await period.selectOption({ label: "2026-Q1" });
  await expect(panel).toHaveCount(0);
  await expect(page.getByText("Checking comparison…")).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("a failed comparison can be retried without losing dashboard figures", async ({ page }) => {
  await page.route("**/Period/1/komptine**", (route) => route.abort(), { times: 1 });
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("Could not verify");
  await expect(page.locator(".metric strong").first()).toHaveText("€400.00");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("region", { name: "Komptine comparison" })).toBeVisible();
});

test("profile notes persist independently of review marks", async ({
  page,
}) => {
  await page.goto("/");
  const button = page.getByRole("button", {
    name: "Profile notes",
    exact: true,
  });
  await button.click();
  const panel = page.getByRole("dialog", { name: "Company profile notes" });
  await panel.getByLabel("Apply to").selectOption("bank");
  await panel.getByLabel("Text to match").fill("Remote office");
  await panel
    .getByLabel("Profile note", { exact: true })
    .fill("Check the lease agreement");
  await panel.getByRole("button", { name: "Save profile note" }).click();
  await expect(panel.getByText("Check the lease agreement")).toBeVisible();
  await page.reload();
  await button.click();
  await expect(panel.getByText("Check the lease agreement")).toBeVisible();
  await panel.getByText("Edit", { exact: true }).click();
  await panel
    .getByLabel("Profile note", { exact: true })
    .fill("Confirm the rental period");
  await panel.getByText("Save changes").click();
  await expect(panel.getByText("Confirm the rental period")).toBeVisible();
  page.once("dialog", (dialog) => dialog.accept());
  await panel.getByText("Edit", { exact: true }).click();
  await panel.getByText("Archive", { exact: true }).click();
  await expect(panel.getByText("Note archived.")).toBeVisible();
});

test("bank and Visa evidence and corrections", async ({ page }) => {
  const requests: URL[] = [];
  page.on("request", (r) => requests.push(new URL(r.url())));
  await page.goto("/?view=transactions");
  await expect(page.locator(".row")).toHaveCount(3);
  await expect(page.locator(".txnHeader")).toBeVisible();
  await reconcile(page, "Missing support");
  await expect(page.locator(".row")).toHaveCount(1);
  await reconcile(page, "Invoice matched");
  await expect(page.locator(".row")).toHaveCount(1);
  await page.locator(".row").filter({ hasText: "Invoice matched" }).click();
  await expect(page.locator(".relatedPayments")).toContainText("Client BV");
  expect(
    requests.some(
      (url) =>
        url.pathname.replace(/\/$/, "") === "/api/Transaction" &&
        url.searchParams.get("include") === "suppliers",
    ),
  ).toBeTruthy();
  expect(
    requests.some(
      (url) =>
        /^\/api\/Transaction\/\d+\/?$/.test(url.pathname) &&
        url.searchParams.get("include")?.includes("documents"),
    ),
  ).toBeTruthy();
  expect(
    requests.some((url) => url.pathname.replace(/\/$/, "") === "/api/Item"),
  ).toBeFalsy();
  await page.getByText("Back to list").click();
  await openFilters(page);
  await page.getByLabel(/Needs attention/).check();
  await applyFilters(page);
  await expect(page.locator(".row")).toHaveCount(2);
  await openFilters(page);
  await page.getByText("Visa · 1", { exact: true }).click();
  await applyFilters(page);
  await expect(page.locator(".row")).toHaveCount(1);
  await expect(page.locator(".row")).toContainText("Check match");
  await page.locator(".row").click();
  await expect(page.locator(".relatedPayments")).toContainText("Possible");
  await page.locator(".relatedPayments button").first().click();
  await expect(page.getByText("Bank match", { exact: true })).toBeVisible();
  await page.locator("nav").getByText("Costs").click();
  await page.locator(".row").filter({ hasText: "Shop" }).click();
  await page.getByText("Bank match", { exact: true }).click();
  await expect(page.locator(".bankComparison")).toContainText("Possible match");
  await expect(page.locator(".bankComparison")).toContainText("Visa");
  await page.getByText("Correct fields", { exact: true }).click();
  const panel = page.getByRole("dialog", { name: "Correct document fields" });
  await panel.getByLabel("Gross total", { exact: true }).fill("25.50");
  await panel.getByText("Save corrections").click();
  await expect(panel.getByRole("status")).toContainText("next run");
});
test("supplier directory opens evidence and remembers aliases", async ({
  page,
}) => {
  await page.goto("/?view=suppliers");
  await page.getByLabel("Search suppliers").fill("Supplier");
  await page
    .locator(".vendorList button")
    .filter({ hasText: "Supplier" })
    .first()
    .click();
  await page.locator(".vendorRow").first().click();
  await page.getByText("Back to list").click();
  const edit = page.getByRole("button", { name: "Edit supplier profile" });
  await edit.click();
  const panel = page.getByRole("dialog", { name: "Company profile notes" });
  await panel.getByLabel("Apply to").selectOption("alias");
  await panel
    .getByLabel("Profile note", { exact: true })
    .fill("Synthetic Supplier Alias");
  await panel.getByText("Save profile note").click();
  await expect(panel.getByText("Synthetic Supplier Alias")).toBeVisible();
  await page.reload();
  await page
    .locator(".vendorList button")
    .filter({ hasText: "Supplier" })
    .first()
    .click();
  await edit.click();
  await expect(panel.getByText("Synthetic Supplier Alias")).toBeVisible();
});
test("reconciliation filter combines with source, supplier and search", async ({
  page,
}) => {
  await page.goto("/?view=transactions");
  const select = page.getByLabel("Reconciliation type");
  await expect(page.locator(".txnHeader")).toContainText("Supplier");
  await expect(
    page.locator(".supplierCell").filter({ hasText: "Possible · Shop" }),
  ).toHaveCount(1);
  await reconcile(page, "Owner transfer");
  await expect(page.locator(".row")).toHaveCount(0);
  await reconcile(page, "Check match");
  await expect(page.locator(".row")).toHaveCount(1);
  await openFilters(page);
  await page.getByText("Visa · 1", { exact: true }).click();
  await applyFilters(page);
  await page.getByPlaceholder("Search transactions").fill("Shop");
  await openFilters(page);
  await expect(select.locator("option:checked")).toHaveText("Check match · 1");
  await applyFilters(page);
  await expect(page.locator(".row .supplierCell")).toContainText("Shop");
  await reconcile(page, "");
  await page.getByPlaceholder("Search transactions").fill("No such vendor");
  await openFilters(page);
  await expect(select.locator("option:checked")).toHaveText("All types · 0");
});

test("owner transfers are blue and unaccounted transactions stay red", async ({
  page,
}) => {
  await page.route(/\/api\/Transaction\/?\?/, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    for (const { attributes } of json.data) {
      if (attributes.code === "bank") attributes.state = "Owner transfer";
    }
    await route.fulfill({ response, json });
  });
  await page.goto("/?view=transactions");
  const owner = page.locator(".txnState").filter({ hasText: "Owner transfer" });
  await expect(owner).toHaveCSS("color", "rgb(24, 84, 163)");
  await expect(owner).toHaveCSS("background-color", "rgb(230, 241, 255)");
  await expect(
    page.locator(".txnState").filter({ hasText: "Unaccounted" }),
  ).toHaveCSS("color", "rgb(165, 54, 33)");
});

test("transaction date bounds are inclusive and combine with other filters", async ({
  page,
}) => {
  await page.goto("/?view=transactions");
  const start = page.getByLabel("Start date", { exact: true });
  const end = page.getByLabel("End date", { exact: true });
  const rows = page.locator(".row");
  await expect(rows).toHaveCount(3);
  await openFilters(page);
  await start.fill("2026-03-10");
  await end.fill("2026-03-10");
  await applyFilters(page);
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Invoice matched");
  await openFilters(page);
  await end.fill("2026-03-01");
  await expect(page.getByRole("alert")).toContainText("End date must be");
  await expect(
    page.getByRole("button", { name: /Apply filters/ }),
  ).toBeDisabled();
  await start.clear();
  await expect(page.getByText("Bank · 0", { exact: true })).toBeVisible();
  await page.getByLabel("Reconciliation type").selectOption("Check match");
  await applyFilters(page);
  await page.getByPlaceholder("Search transactions").fill("Shop");
  await expect(rows).toHaveCount(1);
  await page.getByRole("button", { name: "Remove Through 2026-03-01" }).click();
  await openFilters(page);
  await expect(end).toHaveValue("");
  await expect(page.getByLabel("Reconciliation type")).toHaveValue(
    "Check match",
  );
});

test("signed amount filters apply, cancel and reset on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 700 });
  await page.goto("/?view=transactions");
  const rows = page.locator(".row");
  await expect(rows).toHaveCount(3);
  const min = page.getByLabel(/Min amount/),
    max = page.getByLabel(/Max amount/);
  await openFilters(page);
  const dialog = page.getByRole("dialog");
  expect(
    await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth),
  ).toBeTruthy();
  await min.fill("-25,50");
  await max.fill("−25.50");
  await expect(rows).toHaveCount(3);
  await applyFilters(page);
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Visa");
  await openFilters(page);
  await min.fill("0");
  await expect(page.getByRole("alert")).toContainText("Maximum");
  await max.clear();
  await page.keyboard.press("Escape");
  await expect(
    page.getByRole("button", { name: "Transaction filters" }),
  ).toBeFocused();
  await expect(rows).toContainText("Visa");
  await openFilters(page);
  await expect(min).toHaveValue("-25,50");
  await page.getByRole("button", { name: "Reset" }).click();
  await min.fill("200.001");
  await expect(page.getByRole("alert")).toContainText("decimal");
  await min.fill("200.00");
  await applyFilters(page);
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText("Bank");
  await openFilters(page);
  await page.getByLabel("Review status").selectOption("reviewed");
  await expect(
    page.getByRole("button", { name: "Apply filters · 0" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(rows).toHaveCount(1);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(rows).toHaveCount(3);
});

test("bank fees and social contributions have separate green filters", async ({
  page,
}) => {
  await page.route(/\/api\/Transaction\/?\?/, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    for (const { attributes } of json.data) {
      if (attributes.code === "bank") attributes.state = "Bank fees";
      if (attributes.code === "near") attributes.state = "Receipt matched";
      if (attributes.kind === "visa") attributes.state = "Social contributions";
    }
    await route.fulfill({ response, json });
  });
  await page.goto("/?view=transactions");
  for (const state of ["Bank fees", "Social contributions"]) {
    await reconcile(page, state);
    await expect(page.locator(".txnState.linked")).toHaveText(state);
    await expect(page.locator(".txnState")).toHaveCSS(
      "color",
      "rgb(24, 99, 77)",
    );
  }
  await openFilters(page);
  await page.getByLabel(/Needs attention/).check();
  await applyFilters(page);
  await expect(page.locator(".row")).toHaveCount(0);
});

test("document and finding resources keep evidence inline and open related profiles", async ({
  page,
}) => {
  const calls: URL[] = [];
  page.on("request", (r) => calls.push(new URL(r.url())));
  await page.goto("/?view=documents");
  await expect(page.locator(".row").first()).toBeVisible();
  expect(
    calls.some(
      (u) =>
        u.pathname.replace(/\/$/, "") === "/api/Document" &&
        !u.searchParams.has("include"),
    ),
  ).toBeTruthy();
  await page.goto("/?view=findings");
  await expect(page.locator(".evidence .sheet img")).toBeVisible();
  expect(
    calls.some(
      (u) =>
        u.pathname.replace(/\/$/, "") === "/api/Finding" &&
        !u.searchParams.has("include"),
    ),
  ).toBeTruthy();
  expect(
    calls.some(
      (u) =>
        u.pathname.startsWith("/api/Finding/") &&
        u.searchParams.get("include")?.includes("documents"),
    ),
  ).toBeTruthy();
  expect(
    calls.some((u) => u.pathname.replace(/\/$/, "") === "/api/Item"),
  ).toBeFalsy();
  await expect(page.getByText("Possible transactions · 1")).toBeVisible();
  await page
    .locator(".relatedSuppliers button")
    .filter({ hasText: "Supplier" })
    .click();
  await expect(page.locator(".vendorTop h2")).toHaveText("Supplier");
});

test("Best match ranks only suggestions and previews without reconciliation", async ({
  page,
}) => {
  await page.goto("/?view=transactions");
  await page.locator(".row").filter({ hasText: "Unaccounted" }).click();
  await page.getByRole("tab", { name: "Best match" }).click();
  const cards = page.locator(".matchChoice");
  await expect(cards).toHaveCount(2);
  await expect(cards.first()).toContainText("Shop");
  await expect(cards.first()).toContainText("0.10 difference");
  await expect(cards.first()).toContainText("2 days apart");
  await expect(page.getByRole("dialog", { name: "Best match" })).toBeVisible();
  await cards.last().click();
  await expect(cards.last()).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("dialog .sheet img")).toHaveAttribute(
    "alt",
    /file.pdf/,
  );
  await cards.first().click();
  await expect(page.locator("dialog .sheet img")).toHaveAttribute(
    "alt",
    /receipt.png/,
  );
  await expect(page.locator("dialog .sheet img")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("tab", { name: "Details" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.locator(".relatedPayments")).toContainText(
    "Document references · 0",
  );
  await page.getByText("Back to list").click();
  await page.locator(".row").filter({ hasText: "Invoice matched" }).click();
  await expect(page.getByRole("tab", { name: "Best match" })).toHaveCount(0);
});

test("mobile Best match switches between ranked list and preview", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?view=transactions");
  await page.locator(".row").filter({ hasText: "Unaccounted" }).click();
  await page.getByRole("tab", { name: "Best match" }).click();
  await page.locator(".matchChoice").first().click();
  await expect(page.locator("dialog .sheet img")).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Accept match" }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "All matches" }).click();
  await expect(page.locator(".matchChoice").first()).toBeVisible();
});

test("gallery distinguishes settled, potential and unaccounted evidence", async ({
  page,
}) => {
  let settled = true;
  await page.route(/\/api\/Document\/?\?/, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    for (const { attributes } of json.data)
      if (attributes.media === "pdf") {
        attributes.state = settled ? "Settled" : "Open";
        attributes.mark = "reviewed";
      }
    await route.fulfill({ response, json });
  });
  await page.goto("/?view=gallery");
  await expect(page.locator(".galleryState.linked")).toHaveCSS(
    "color",
    "rgb(24, 99, 77)",
  );
  await expect(page.locator(".galleryState.candidate")).toHaveText(
    "Possible match",
  );
  await expect(page.locator(".galleryState.candidate")).toHaveCSS(
    "color",
    "rgb(129, 83, 0)",
  );
  settled = false;
  await page.reload();
  await expect(page.locator(".galleryState.open")).toHaveCSS(
    "color",
    "rgb(165, 54, 33)",
  );
});

test("transaction ZIP download and persistent item comments", async ({
  page,
}) => {
  await page.goto("/?view=transactions");
  await page.getByLabel("Select transaction").first().check();
  const file = page.waitForEvent("download", { timeout: 7000 });
  await page.getByRole("button", { name: "Export UBL · 1" }).click();
  expect((await file).suggestedFilename()).toBe("transactions-ubl.zip");
  for (const section of ["transactions", "documents"]) {
    await page.goto("/?view=" + section);
    await page.locator(".row").first().click();
    await page.locator(".comments summary").click();
    await page
      .getByLabel("Comment", { exact: true })
      .fill("Discuss " + section);
    await page.getByRole("button", { name: "Add comment" }).click();
    await expect(page.locator(".comments article").first()).toContainText(
      "Discuss " + section,
    );
    await page.reload();
    await page.locator(".row").first().click();
    await page.locator(".comments summary").click();
    await expect(page.locator(".comments article").first()).toContainText(
      "Discuss " + section,
    );
  }
});

test("Back and Forward restore a filtered transaction list and gallery preview", async ({
  page,
}) => {
  await page.goto("/?view=transactions");
  await reconcile(page, "Check match");
  await page.locator(".row").click();
  await expect(page.locator(".relatedPayments")).toBeVisible();
  await page.goBack();
  await expect(page.locator(".txnHeader")).toBeVisible();
  await expect(page.locator(".row")).toHaveCount(1);
  await openDocumentGallery(page);
  await page.locator(".galleryState.candidate").click();
  await expect(page.locator("dialog .sheet img")).toBeVisible();
  await page.getByText("Open review").click();
  await expect(page.locator(".inspector h2")).toContainText("Shop");
  await page.goBack();
  await expect(page.locator("dialog .sheet img")).toBeVisible();
  await page.goBack();
  await expect(
    page.getByRole("dialog", { name: "Document preview" }),
  ).toHaveCount(0);
  await page.goBack();
  await expect(page).toHaveURL(/view=documents/);
  await page.goBack();
  await expect(page.locator(".txnHeader")).toBeVisible();
  await expect(page.locator(".row")).toHaveCount(1);
  await page.goForward();
  await expect(page).toHaveURL(/view=documents/);
  await page.goForward();
  await expect(page.locator(".galleryState.candidate")).toBeVisible();
});

test("accept a gallery payment and keep it across reloads", async ({
  page,
}) => {
  await page.goto("/?view=gallery");
  await page.locator(".galleryState.candidate").click();
  await expect(
    page.getByRole("complementary", { name: "Bank match" }),
  ).toBeVisible();
  await expect(page.locator("dialog .sheet img")).toBeVisible();
  const accept = page.getByRole("button", { name: "Accept match" });
  await expect(accept).toBeDisabled();
  await page.getByText("Search other bank", { exact: false }).click();
  await expect(page.locator(".matchSearch label")).toHaveCount(1);
  await page.getByLabel("Select this transaction").check();
  await accept.click();
  await expect(page.locator(".bankComparison h3")).toHaveText(
    "Document matched",
  );
  await page.keyboard.press("Escape");
  await expect(page.locator(".galleryState.linked")).toHaveCount(1);
  await page.goto("/?view=transactions");
  await page.locator(".row").filter({ hasText: "Receipt matched" }).click();
  await expect(page.locator(".relatedPayments")).toContainText(
    "Accepted by reviewer",
  );
});

test("gallery requests the cover even when the evidence opens on page two", async ({
  page,
}) => {
  const covers: URL[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.includes("/preview") && url.searchParams.has("thumbnail"))
      covers.push(url);
  });
  await page.route(/\/api\/Detail\/\d+/, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    json.data.attributes.page = 2;
    await route.fulfill({ response, json });
  });
  await page.goto("/?view=gallery");
  await page.getByLabel("File format").selectOption("pdf");
  await expect(page.locator(".tile img")).toBeVisible();
  expect(covers.length).toBeGreaterThan(0);
  for (const url of covers) expect(url.searchParams.get("page")).toBe("1");
  await page.locator(".tile").click();
  await expect(page.locator("dialog .pages")).toHaveText("2 / 2");
});

test("unaccounted gallery items show searchable payments in the modal", async ({
  page,
}) => {
  await page.route(/\/api\/Detail\/\d+/, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    const detail = json.data.attributes;
    detail.fields = JSON.stringify({
      ...JSON.parse(detail.fields),
      bank_review: {
        status: "No match",
        matches: [],
        reason: "No automatic match.",
      },
    });
    await route.fulfill({ response, json });
  });
  await page.goto("/?view=gallery");
  await page.locator(".tile").first().click();
  const panel = page.getByRole("complementary", { name: "Bank match" });
  await expect(panel).toBeVisible();
  await panel.getByLabel("Search open transactions").fill("Shop City");
  await panel.getByRole("radio").check();
  await expect(
    panel.getByRole("button", { name: "Accept match" }),
  ).toBeEnabled();
  await expect(page.locator("dialog .sheet img")).toBeVisible();
});
