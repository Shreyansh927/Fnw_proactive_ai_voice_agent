const { contextBridge } = require('electron');

// Minimal bridge. No secrets exposed; app talks to local backend via HTTP.
contextBridge.exposeInMainWorld('desktop', {
  platform: process.platform,
  version: '0.1.0'
});
