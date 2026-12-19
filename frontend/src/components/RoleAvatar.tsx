import { Bot, User } from "lucide-react";
import { useState } from "react";
import { roleAvatarUrl } from "../features/roles/roleCatalog";
import { FishFace } from "../features/roles/FishFace";
import type { FishMood } from "../features/roles/fishMood";

export function RoleAvatar({ roleId, fallback, mood }: { roleId?: string; fallback: "user" | "assistant"; mood?: FishMood }) {
  const avatarUrl = roleAvatarUrl(roleId);
  const [failedUrl, setFailedUrl] = useState("");
  const showImage = Boolean(avatarUrl && failedUrl !== avatarUrl);
  return (
    <div aria-hidden="true" className={`avatar ${showImage ? "avatar-image" : ""}`}>
      {showImage ? (
        <img alt="" src={avatarUrl} onError={() => setFailedUrl(avatarUrl)} />
      ) : fallback === "user" ? (
        <User size={16} />
      ) : (
        <Bot size={16} />
      )}
      {mood && roleId === "dafeiyu" && fallback === "assistant" && <FishFace mood={mood} />}
    </div>
  );
}
