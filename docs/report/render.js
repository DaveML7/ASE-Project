// Renders docs/report/report.html to docs/Monster_Tamers_Final_Report.pdf (Playwright).
const { chromium } = require("playwright");
const path = require("path");
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.goto("file://" + path.resolve(__dirname, "report.html"));
  await p.pdf({ path: path.resolve(__dirname, "../Monster_Tamers_Final_Report.pdf"), format: "A4", printBackground: true,
    displayHeaderFooter: true, headerTemplate: "<span></span>",
    footerTemplate: '<div style="font:8px sans-serif;color:#667;width:100%;text-align:center">Monster Tamers · Final report · <span class="pageNumber"></span>/<span class="totalPages"></span></div>',
    margin: { top: "18mm", bottom: "18mm", left: "17mm", right: "17mm" } });
  await b.close();
})();
