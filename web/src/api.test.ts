import { beforeEach, expect, it } from "vitest";
import { connectFromHash, loadSettings } from "./api";

const at = (href: string) => new URL(href) as unknown as Location;
beforeEach(() => localStorage.clear());

it("connects from the token link on this computer", () => {
  connectFromHash(at("http://127.0.0.1:8420/#token=abc_-1"));
  expect(loadSettings()).toEqual({ base: "http://127.0.0.1:8420", token: "abc_-1" });
});

it("ignores a token link on any other site", () => {
  connectFromHash(at("https://clipper-lake.vercel.app/#token=abc"));
  expect(loadSettings()).toEqual({ base: "", token: "" });
});
