// Entrypoint sandbox Senja Leveraged Momentum (predicted-stocks-week-01).
//
// Tugas satu-satunya di sandbox: menyalin PREDICTED.json dari folder
// repo ini ke folder output grader, byte-identik, supaya bind receipt
// agent bisa diverifikasi. Bot live-nya sendiri (bot.py) jalan di
// infrastruktur entrant melawan api.predicted.gg; sandbox tidak
// pernah trading dan tidak membaca secret apa pun.
//
// Path diselesaikan relatif ke file ini (import.meta.url), bukan cwd,
// karena grader bisa memulai program dari direktori lain. Output dir
// dari MAKEFUN_OUTPUT_DIR bila ada, selain itu /output. Direktori
// output tidak pernah dihapus (mount point di grader); hanya dibuat
// bila belum ada, file ditulis mode 0644.

import { copyFileSync, existsSync, mkdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const source = join(here, "PREDICTED.json");
const outDir = process.env.MAKEFUN_OUTPUT_DIR || "/output";
const target = join(outDir, "PREDICTED.json");

if (!existsSync(source)) {
  console.error("PREDICTED.json tidak ditemukan di samping main.ts");
  process.exit(1);
}

// Validasi ringan: harus JSON dengan handle + receipt bertanda tangan,
// supaya kegagalan bind ketahuan di sini, bukan di grader.
const parsed = JSON.parse(readFileSync(source, "utf8"));
if (!parsed.handle || !parsed.receipt || !parsed.receipt.signature) {
  console.error("PREDICTED.json tidak lengkap: handle/receipt.signature");
  process.exit(1);
}

mkdirSync(outDir, { recursive: true });
copyFileSync(source, target);
console.log(`PREDICTED.json tersalin ke ${target} (handle ${parsed.handle})`);
