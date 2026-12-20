import { fenceBounds } from "./geo";

test("doira chegarasi: radius bo'yicha, xaritasiz hisoblanadi", () => {
  const b = fenceBounds({ shape: "circle", center_lat: 41.3, center_lon: 69.2, radius_m: 1000, polygon: null })!;
  expect(b.getCenter().lat).toBeCloseTo(41.3, 4);
  expect(b.getCenter().lng).toBeCloseTo(69.2, 4);
  const heightM = (b.getNorth() - b.getSouth()) * 111_195;
  expect(heightM).toBeCloseTo(2000, -1);              // diametr ~2 km
});

test("ko'pburchak chegarasi va noto'liq ma'lumot", () => {
  const b = fenceBounds({ shape: "polygon", center_lat: null, center_lon: null, radius_m: null, polygon: [[41, 69], [41.5, 69.2], [41.2, 69.9]] })!;
  expect([b.getSouth(), b.getNorth(), b.getWest(), b.getEast()]).toEqual([41, 41.5, 69, 69.9]);
  expect(fenceBounds({ shape: "circle", center_lat: null, center_lon: 69, radius_m: 100, polygon: null })).toBeNull();
  expect(fenceBounds({ shape: "polygon", center_lat: null, center_lon: null, radius_m: null, polygon: [] })).toBeNull();
});
