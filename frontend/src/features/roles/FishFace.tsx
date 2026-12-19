import type { FishMood } from "./fishMood";
import "./fish.css";

export function FishFace({ mood }: { mood: FishMood }) {
  return <span aria-hidden="true" className="fish-face" data-mood={mood}
    style={{ backgroundImage: "url(/assets/avatars/dafeiyu_moods.png)" }} />;
}
