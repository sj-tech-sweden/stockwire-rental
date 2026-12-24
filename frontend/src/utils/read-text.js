// Reads printed text in a picture. The reader is large, so it is loaded the first time it is used.
const LEAST_CONFIDENCE = 30
const MOST_LINES = 6

let worker

/** The lines that are worth showing, from the answer of tesseract.js. */
export function linesOf(data) {
  return (data.blocks || [])
    .flatMap(block => block.paragraphs)
    .flatMap(paragraph => paragraph.lines)
    .filter(line => line.confidence > LEAST_CONFIDENCE)
    .map(line => line.text.replace(/\s+/g, ' ').trim())
    .filter(text => text.length > 1)
    .slice(0, MOST_LINES)
}

export async function readText(picture) {
  worker ||= import('tesseract.js').then(({ createWorker }) => createWorker('eng'))
  try {
    const { data } = await (await worker).recognize(picture, {}, { blocks: true })
    return linesOf(data)
  } catch (error) {
    worker = undefined // try to load it again next time
    throw error
  }
}
