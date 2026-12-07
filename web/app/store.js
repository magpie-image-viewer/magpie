// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/store.js - the user's state of the browser version (marks for now). MemoryStore keeps it for the session;
// the Magpie folder and IndexedDB stores come with the folder screens.
export class MemoryStore {
  constructor() { this.m = new Map(); }
  async marks(d) { return this.m.get(d) || {}; }
  async setMarks(d, ents) { this.m.set(d, ents); }
}
