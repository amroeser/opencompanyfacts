from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="DocTable")



@_attrs_define
class DocTable:
    """ 
        Attributes:
            id (str):
            filing_id (str):
            ordinal (int):
            page (Union[None, int]):
            char_offset (Union[None, int]):
            caption (Union[None, str]):
            unit_text (Union[None, str]):
            currency (Union[None, str]):
            n_rows (int):
            n_cols (int):
            header (list[list[str]]):
            method (str):
            quality (float):
            rows (Union[None, Unset, list[list[str]]]):
            kpis (Union[Unset, list[str]]):
     """

    id: str
    filing_id: str
    ordinal: int
    page: Union[None, int]
    char_offset: Union[None, int]
    caption: Union[None, str]
    unit_text: Union[None, str]
    currency: Union[None, str]
    n_rows: int
    n_cols: int
    header: list[list[str]]
    method: str
    quality: float
    rows: Union[None, Unset, list[list[str]]] = UNSET
    kpis: Union[Unset, list[str]] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        filing_id = self.filing_id

        ordinal = self.ordinal

        page: Union[None, int]
        page = self.page

        char_offset: Union[None, int]
        char_offset = self.char_offset

        caption: Union[None, str]
        caption = self.caption

        unit_text: Union[None, str]
        unit_text = self.unit_text

        currency: Union[None, str]
        currency = self.currency

        n_rows = self.n_rows

        n_cols = self.n_cols

        header = []
        for header_item_data in self.header:
            header_item = header_item_data


            header.append(header_item)



        method = self.method

        quality = self.quality

        rows: Union[None, Unset, list[list[str]]]
        if isinstance(self.rows, Unset):
            rows = UNSET
        elif isinstance(self.rows, list):
            rows = []
            for rows_type_0_item_data in self.rows:
                rows_type_0_item = rows_type_0_item_data


                rows.append(rows_type_0_item)


        else:
            rows = self.rows

        kpis: Union[Unset, list[str]] = UNSET
        if not isinstance(self.kpis, Unset):
            kpis = self.kpis




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "filing_id": filing_id,
            "ordinal": ordinal,
            "page": page,
            "char_offset": char_offset,
            "caption": caption,
            "unit_text": unit_text,
            "currency": currency,
            "n_rows": n_rows,
            "n_cols": n_cols,
            "header": header,
            "method": method,
            "quality": quality,
        })
        if rows is not UNSET:
            field_dict["rows"] = rows
        if kpis is not UNSET:
            field_dict["kpis"] = kpis

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        filing_id = d.pop("filing_id")

        ordinal = d.pop("ordinal")

        def _parse_page(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        page = _parse_page(d.pop("page"))


        def _parse_char_offset(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        char_offset = _parse_char_offset(d.pop("char_offset"))


        def _parse_caption(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        caption = _parse_caption(d.pop("caption"))


        def _parse_unit_text(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        unit_text = _parse_unit_text(d.pop("unit_text"))


        def _parse_currency(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        currency = _parse_currency(d.pop("currency"))


        n_rows = d.pop("n_rows")

        n_cols = d.pop("n_cols")

        header = []
        _header = d.pop("header")
        for header_item_data in (_header):
            header_item = cast(list[str], header_item_data)

            header.append(header_item)


        method = d.pop("method")

        quality = d.pop("quality")

        def _parse_rows(data: object) -> Union[None, Unset, list[list[str]]]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                rows_type_0 = []
                _rows_type_0 = data
                for rows_type_0_item_data in (_rows_type_0):
                    rows_type_0_item = cast(list[str], rows_type_0_item_data)

                    rows_type_0.append(rows_type_0_item)

                return rows_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, list[list[str]]], data)

        rows = _parse_rows(d.pop("rows", UNSET))


        kpis = cast(list[str], d.pop("kpis", UNSET))


        doc_table = cls(
            id=id,
            filing_id=filing_id,
            ordinal=ordinal,
            page=page,
            char_offset=char_offset,
            caption=caption,
            unit_text=unit_text,
            currency=currency,
            n_rows=n_rows,
            n_cols=n_cols,
            header=header,
            method=method,
            quality=quality,
            rows=rows,
            kpis=kpis,
        )


        doc_table.additional_properties = d
        return doc_table

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
