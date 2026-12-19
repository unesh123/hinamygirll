import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import CapabilitiesPage from "./CapabilitiesPage";
import { useCapabilities } from "../../features/providers/hooks/useCapabilities";
vi.mock("../../features/providers/hooks/useCapabilities", () => ({ useCapabilities: vi.fn() }));
const hook = vi.mocked(useCapabilities);
function setup(error: string | null = null) {
  hook.mockReturnValue({
    loading: false, error, refetch: vi.fn(),
    capabilities: {
      providers: [], features: {speech:false},
      memoryRuntime: {status:"degraded", degraded:true, activeProvider:"hash", extractionEnabled:false,
        message:"Basic keyword memory is active."},
      toolAudit: {total:2, counts:{real:1,broken:1}, scope:"Bounded local probes.",
        tools:[
          {name:"file_read",displayName:"Read file",classification:"real",reason:"Contract passed.",enabled:true,probeCurrent:true},
          {name:"web_search",displayName:"Search web",classification:"broken",reason:"No result.",enabled:true,probeCurrent:false}
        ]}
    }
  } as unknown as ReturnType<typeof useCapabilities>);
}
describe("CapabilitiesPage", () => {
  it("shows degraded embeddings and failed tools without green assumptions", () => {
    setup(); render(<CapabilitiesPage/>);
    expect(screen.getByText(/Hash fallback is active/)).toBeInTheDocument();
    expect(screen.getByText("Model fact extraction: Off")).toBeInTheDocument();
    expect(screen.getByText(/Evidence missing or out of date/)).toBeInTheDocument();
    fireEvent.change(screen.getByRole("searchbox"), {target:{value:"file_read"}});
    expect(screen.getByText("Read file")).toBeInTheDocument();
    expect(screen.queryByText("Search web")).not.toBeInTheDocument();
  });
  it("reports backend failure and never assumes a configured real brain", () => {
    setup("Connection refused"); render(<CapabilitiesPage/>);
    expect(screen.getByText(/Backend status unavailable: Connection refused/)).toBeInTheDocument();
    expect(screen.getByText("No configured real brain reported.")).toBeInTheDocument();
  });
});
