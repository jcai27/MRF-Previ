import NLSearch from "./components/NLSearch";
import RatesTable from "./components/RatesTable";

export default function App() {
  return (
    <div>
      <h1>Previ-MRF Rate Explorer</h1>
      <p className="subtitle">
        Negotiated rates for behavioral health CPT codes, extracted from the Blue Essentials in-network MRF file.
      </p>
      <NLSearch />
      <RatesTable />
    </div>
  );
}
