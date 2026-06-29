import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion"
import { FileText } from "lucide-react";

export default function ResumeViewer() {
  // The 'resumes' object is passed as a prop from the Python script
  const { resumes } = props;

  if (!resumes || Object.keys(resumes).length === 0) {
    return <div>No resumes to display.</div>;
  }

  return (
    <Accordion type="single" collapsible className="w-full">
      {Object.entries(resumes).map(([filename, content], index) => (
        <AccordionItem value={`item-${index}`} key={filename}>
          <AccordionTrigger>
            <div className="flex items-center gap-2">
              <FileText className="h-4 w-4" />
              <span>{filename}</span>
            </div>
          </AccordionTrigger>
          <AccordionContent>
            {/* Using a div with pre-wrap to preserve formatting like newlines */}
            <div className="text-xs p-2 bg-neutral-100 dark:bg-neutral-800 rounded-md" style={{ whiteSpace: 'pre-wrap' }}>
              {content}
            </div>
          </AccordionContent>
        </AccordionItem>
      ))}
    </Accordion>
  );
}