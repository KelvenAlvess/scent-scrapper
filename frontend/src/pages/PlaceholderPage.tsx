import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

interface PlaceholderPageProps {
  title: string;
  stage: string;
  description: string;
}

export function PlaceholderPage({ title, stage, description }: PlaceholderPageProps) {
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
        <Badge variant="secondary">{stage}</Badge>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Em preparação</CardTitle>
          <CardDescription>{description}</CardDescription>
        </CardHeader>
        <CardContent className="text-sm text-muted-foreground">
          Esta rota já faz parte da estrutura do MVP e será populada após as APIs correspondentes
          estarem implementadas.
        </CardContent>
      </Card>
    </div>
  );
}
