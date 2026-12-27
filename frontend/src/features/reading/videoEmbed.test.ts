import { describe, expect, it } from "vitest";
import { isDirectVideo, videoEmbed } from "./videoEmbed";

describe("right-pane media destinations", () => {
  it("retains only supported video identity and timing fields", () => {
    expect(videoEmbed(new URL("https://youtu.be/123456789ab?t=24s&secret=ignore")))
      .toBe("https://www.youtube-nocookie.com/embed/123456789ab?start=24");
    expect(videoEmbed(new URL("https://www.bilibili.com/video/BV1Va4y167wd?p=-1&t=bad")))
      .toBe("https://player.bilibili.com/player.html?bvid=BV1Va4y167wd&autoplay=0&danmaku=0");
    expect(isDirectVideo(new URL("https://example.org/test.WEBM?token=1"))).toBe(true);
  });
  it.each(["http://youtu.be/123456789ab","https://www.youtube.com.example.org/watch?v=123456789ab",
    "https://youtu.be:9090/123456789ab","https://youtu.be/a%2Fb","https://example.org/video/BV1Va4y167wd"])
  ("does not grant player permissions to %s", url => expect(videoEmbed(new URL(url))).toBeNull());
});
