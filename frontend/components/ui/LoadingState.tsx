import Spinner from './Spinner';

/** Loading state (role="status" and the text «Завантаження…» — in Spinner). */
export default function LoadingState({ size = 'lg' }: { size?: 'sm' | 'md' | 'lg' }) {
  return (
    <div className="flex justify-center py-16">
      <Spinner size={size} />
    </div>
  );
}
