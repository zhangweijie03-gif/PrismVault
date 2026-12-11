chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "prismvault-save-image",
    title: "保存到 棱镜库 (PrismVault)",
    contexts: ["image"],
  });
});

chrome.contextMenus.onClicked.addListener(async (info) => {
  if (info.menuItemId !== "prismvault-save-image" || !info.srcUrl) return;
  try {
    await fetch("http://127.0.0.1:8788/api/clip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: info.srcUrl, page: info.pageUrl || "" }),
    });
  } catch (err) {
    console.error("PrismVault clipper error:", err);
  }
});
