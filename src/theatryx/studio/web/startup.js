// A failed import stays failed in this document's module map. Only reload
// during startup, before the user can make edits or submit a request.
const message = document.getElementById("startup");
const key = "studio-startup-retried";
try {
  await import("./app.js");
  message.remove();
  document.body.inert = false;
  try {
    sessionStorage.removeItem(key);
  } catch {
    // Storage is optional.
  }
} catch (error) {
  console.error("Studio startup failed", error);
  message.textContent = "Studio could not start. Check the local server, then reload this page.";
  try {
    if (error instanceof TypeError && !sessionStorage.getItem(key)) {
      sessionStorage.setItem(key, "1");
      message.textContent = "Studio connection interrupted. Retrying once…";
      setTimeout(() => location.reload(), 250);
    } else {
      sessionStorage.removeItem(key);
    }
  } catch {
    // Without session storage, leave the manual recovery message in place.
  }
}
