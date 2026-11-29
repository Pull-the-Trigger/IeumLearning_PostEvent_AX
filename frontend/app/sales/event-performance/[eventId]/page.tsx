import { SalesPerformanceDetailPage } from "@/components/sales-performance-detail-page";

export default async function SalesPerformanceDetailRoute({ params }: { params: Promise<{ eventId: string }> }) {
  const { eventId } = await params;
  return <SalesPerformanceDetailPage initialEventId={eventId} />;
}
