export type AvailabilityLevel = 'high' | 'moderate' | 'low' | 'full' | 'unknown';

export type CarparkSource =
    | 'hdb'
    | 'lta'
    | 'ura'
    | 'ura_lot'
    | 'nus'
    | 'smu'
    | 'ite'
    | 'suss'
    | 'sim'
    | 'jtc'
    | 'nparks'
    | 'parkingkaki'
    | 'capitaland'
    | 'osm'
    | 'supplemental';

export interface CarparkRateSchedule {
    vehicleType: string;
    startTime: string;
    endTime: string;
    weekdayRate: string | null;
    weekdayMin: string | null;
    saturdayRate: string | null;
    saturdayMin: string | null;
    sundayPhRate: string | null;
    sundayPhMin: string | null;
    remarks: string | null;
}

export interface Carpark {
    id: string;
    name: string;
    address: string;
    lat: number;
    lng: number;
    availableLots: number;
    totalLots: number;
    lotTypes?: {
        lotType: string;
        availableLots: number;
        totalLots: number;
    }[];
    availabilityLevel: AvailabilityLevel;
    walkingMinutes: number;
    hourlyRate: number;
    weekendRate?: number;
    isSheltered: boolean | null;
    carparkType?: string;
    distance: number; // in meters
    nightParking?: boolean | null;
    source?: CarparkSource; // data source
    // Parking rates from maintained rate sources — only populated when a source
    // publishes a monetary rate; JTC and NParks metadata intentionally stay unknown.
    // where a name match was found; undefined means "data not available".
    weekdaysRate1?: string;
    weekdaysRate2?: string;
    saturdayRate?: string;
    sundayPhRate?: string;
    rateSchedules?: CarparkRateSchedule[];
    rateSource?: string;
    rateSourceUrl?: string;
    rateAsOf?: string;
    rateValidUntil?: string;
    // HDB pricing metadata
    freeParking?: string;
    shortTermParking?: string;
    isCentral?: boolean;
    isPeak?: boolean;
    availabilityUpdatedAt?: string;
}

export function getAvailabilityColor(level: AvailabilityLevel): string {
    switch (level) {
        case 'high':
            return '#10B981'; // Emerald green
        case 'moderate':
            return '#F59E0B'; // Amber
        case 'low':
            return '#F59E0B'; // Amber
        case 'full':
            return '#EF4444'; // Red
        case 'unknown':
            return '#9CA3AF'; // Grey
    }
}

const CARPARK_TYPE_LABELS: Record<string, string> = {
    'SURFACE CAR PARK': 'Surface Carpark',
    'MULTI-STOREY CAR PARK': 'Multi-Storey Carpark',
    'BASEMENT CAR PARK': 'Basement Carpark',
    'COVERED CAR PARK': 'Covered Carpark',
    'MECHANISED CAR PARK': 'Mechanised Carpark',
    'MECHANISED AND SURFACE CAR PARK': 'Mechanised & Surface Carpark',
    'SURFACE/MULTI-STOREY CAR PARK': 'Surface / Multi-Storey Carpark',
};

export function formatCarparkType(raw?: string): string {
    if (!raw) return 'Carpark';
    return CARPARK_TYPE_LABELS[raw.toUpperCase()] ?? raw;
}

export function getAvailabilityText(carpark: Carpark): string {
    if (carpark.availabilityLevel === 'unknown') {
        return 'Live availability unavailable';
    }
    if (carpark.availabilityLevel === 'full') {
        return 'Full';
    }
    if (carpark.totalLots === 0) {
        return `${carpark.availableLots} lots available`;
    }
    return `${carpark.availabilityLevel.charAt(0).toUpperCase() + carpark.availabilityLevel.slice(1)} — ${carpark.availableLots} lots`;
}

export function sortCarparks(
    carparks: Carpark[],
    sortBy: 'nearby' | 'cheapest' | 'closest' | 'available'
): Carpark[] {
    const sorted = [...carparks];

    switch (sortBy) {
        case 'cheapest':
            return sorted.sort((a, b) => a.hourlyRate - b.hourlyRate);
        case 'closest':
            return sorted.sort((a, b) => a.walkingMinutes - b.walkingMinutes);
        case 'available':
            return sorted.sort((a, b) => {
                const aUnknown = a.availabilityLevel === 'unknown';
                const bUnknown = b.availabilityLevel === 'unknown';
                if (aUnknown !== bUnknown) return aUnknown ? 1 : -1;
                return b.availableLots - a.availableLots;
            });
        case 'nearby':
        default:
            // Prefer availability that is known to be useful, then shorter walks.
            const availabilityOrder: Record<AvailabilityLevel, number> = {
                high: 0,
                moderate: 1,
                low: 2,
                unknown: 3,
                full: 4,
            };
            return sorted.sort((a, b) => {
                const availabilityDifference = availabilityOrder[a.availabilityLevel] - availabilityOrder[b.availabilityLevel];
                if (availabilityDifference !== 0) return availabilityDifference;
                return a.walkingMinutes - b.walkingMinutes;
            });
    }
}
