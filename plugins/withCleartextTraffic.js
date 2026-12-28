const { withAndroidManifest } = require('@expo/config-plugins');

/**
 * Enable cleartext HTTP/WS traffic in Android release builds so the app can
 * talk to both HTTP backends and the Pi's local offline LAN server (:8081).
 */
module.exports = function withCleartextTraffic(config) {
  return withAndroidManifest(config, (mod) => {
    const app = mod.modResults.manifest.application?.[0];
    if (app && app.$) {
      app.$['android:usesCleartextTraffic'] = 'true';
    }
    return mod;
  });
};
