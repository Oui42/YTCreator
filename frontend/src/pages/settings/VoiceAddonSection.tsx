import { useQuery } from "@tanstack/react-query";
import { voiceApi } from "../../lib/api";
import { contentKeys } from "../../lib/events";
import { AddonCard } from "../VoicePage";

/** Settings → AI: the optional "voice and avatar" add-on (stage 7). */
export default function VoiceAddonSection() {
  const { data } = useQuery({ queryKey: contentKeys.voice, queryFn: voiceApi.status });
  return data ? <AddonCard status={data} compact /> : null;
}
