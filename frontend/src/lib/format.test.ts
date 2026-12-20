import { formatDate, formatDateTime } from "./format";

test("DD.MM.YYYY, Asia/Tashkent (UTC+5)", () => {
  expect(formatDate("2026-03-05T10:00:00Z")).toBe("05.03.2026");
  // UTC 20:30 -> Toshkentda ertasi kun 01:30
  expect(formatDateTime("2026-03-05T20:30:00Z")).toBe("06.03.2026 01:30");
});
