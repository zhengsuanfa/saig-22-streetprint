// Browser console filter shared by REAL-02 and its replay. The formal-export refusal is an expected 409
// (EXPORT_BLOCKED, red line kept) and Chrome logs every failed fetch as a console error; anything else counts.
export const EXPECTED_409 = /status of 409 \(Conflict\)/

export function consoleCollector() {
  const errors: string[] = []
  const expected: string[] = []
  const onConsole = (m: { type(): string; text(): string }) => {
    if (m.type() !== 'error') return
    if (EXPECTED_409.test(m.text())) expected.push(m.text())
    else errors.push(m.text())
  }
  return { errors, expected, onConsole }
}
