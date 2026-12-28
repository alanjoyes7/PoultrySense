let previous;
self.onmessage = async ({data: {bitmap, reason, tab, boxes}}) => {
  try {
    const scale = Math.min(1, 1152 / Math.max(bitmap.width, bitmap.height));
    const image = new OffscreenCanvas(Math.round(bitmap.width * scale), Math.round(bitmap.height * scale));
    image.getContext("2d").drawImage(bitmap, 0, 0, image.width, image.height);
    const thumb = new OffscreenCanvas(16, 16).getContext("2d");
    thumb.drawImage(image, 0, 0, 16, 16);
    const pixels = thumb.getImageData(0, 0, 16, 16).data;
    if (reason === "auto" && previous &&
        pixels.reduce((sum, v, i) => sum + Math.abs(v - previous[i]), 0) < pixels.length * 5) {
      return postMessage({message: "Similar photo skipped"});
    }
    const body = await image.convertToBlob({type: "image/jpeg", quality: .86});
    const headers = {"X-Farm-Tab": tab};
    if (boxes) headers["X-Reviewed-Boxes"] = JSON.stringify(boxes);
    const result = await fetch("/api/samples?reason=" + reason, {
      method: "POST", redirect: "error", headers, body
    });
    if (result.status === 409) return postMessage({error:true, message:"Queue full. Run pull_samples.py on your laptop."});
    if (!result.ok) throw Error();
    const {count, duplicate} = await result.json();
    previous = pixels;
    postMessage({message: (duplicate ? "Already saved" : boxes ? "Saved with labels" : "Saved for review") + " · " + count + "/80"});
  } catch {
    postMessage({error:true, message:"Photo not confirmed. Check sign-in, browser support and connection."});
  } finally {
    bitmap.close();
  }
};
