import { expect, test } from "vitest";
import { fenceCenter, haversineKm } from "./geo";

test("haversine: Toshkent–Samarqand ≈ 265 km, bir nuqta 0", () => {
  expect(haversineKm([41.3111, 69.2797], [39.6542, 66.9597])).toBeGreaterThan(255);
  expect(haversineKm([41.3111, 69.2797], [39.6542, 66.9597])).toBeLessThan(275);
  expect(haversineKm([41, 69], [41, 69])).toBe(0);
});
test("geozona markazi: aylana va ko'pburchak", () => {
  expect(fenceCenter({ center_lat: 41, center_lon: 69, polygon: null })).toEqual([41, 69]);
  expect(fenceCenter({ center_lat: null, center_lon: null, polygon: [[0, 0], [2, 0], [2, 2], [0, 2]] })).toEqual([1, 1]);
  expect(fenceCenter({ center_lat: null, center_lon: null, polygon: null })).toBeNull();
});
