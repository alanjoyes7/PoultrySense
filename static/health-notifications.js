// Notifications are requested by a signed-in, visible dashboard only.
// No push subscription, background polling, data cache or camera access.
self.addEventListener("notificationclick", event => {
  event.notification.close();
  event.waitUntil((async () => {
    const tabs = await self.clients.matchAll({type:"window", includeUncontrolled:true});
    const dashboard = tabs.find(c => new URL(c.url).pathname === "/dashboard");
    if (dashboard) return dashboard.focus();
    return self.clients.openWindow("/dashboard");
  })());
});
