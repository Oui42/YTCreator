import type { LucideIcon } from "lucide-react";
import EmptyState from "../components/EmptyState";
import PageHeader from "../components/PageHeader";
import { t } from "../i18n";

export default function PlaceholderPage({
  page,
  icon,
  stage,
}: {
  page: string;
  icon: LucideIcon;
  stage: "stage1" | "stage2" | "stage3";
}) {
  return (
    <>
      <PageHeader title={t(`pages.${page}.title`)} subtitle={t(`pages.${page}.subtitle`)} />
      <EmptyState icon={icon} text={t(`pages.${page}.empty`)} hint={t(`common.${stage}`)} />
    </>
  );
}
