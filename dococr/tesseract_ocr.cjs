const path = require("node:path");

async function main() {
    const [runtime, file, language] = process.argv.slice(2);
    const { createWorker, PSM } = require(path.join(runtime, "node_modules", "tesseract.js"));
    const worker = await createWorker(language, 1, {
        langPath: runtime,
        gzip: false,
        cacheMethod: "none",
    });
    try {
        await worker.setParameters({ tessedit_pageseg_mode: PSM.SPARSE_TEXT });
        const result = await worker.recognize(file, {}, { tsv: true });
        process.stdout.write(result.data.tsv);
    } finally {
        await worker.terminate();
    }
}

main().catch(error => {
    process.stderr.write(String(error));
    process.exitCode = 1;
});
